"""Sandbox scoring hotfixes: fingerprinted, dual-reported corrections to how runs are scored.

The scorer is the vendored Dojo pin (``vendor/llm-dojo-scoring``, never edited) plus the sandbox
code that calls it. A scoring defect the experiments cannot wait for is corrected here, under an
id (``SHF-001`` ...), and never silently:

- **Bound to the code it corrects.** Each fix lists its targets (``module:qualname``) with the
  sha256 of the target's source (``inspect.getsource``) it was validated against,
  ``file:<repo path>`` with the sha256 of a reviewed data file the fix reads
  (``file:<repo path>#<key>`` hashes only that top-level JSON key, canonically serialised), or
  ``value:<module>:<name>`` with the sha256 of a module constant's value (a regex, a set of
  tokens, a dispatch table: it has no source text to hash). When a vendor
  refresh or an edit changes a target, the fix is ``stale``: it is not applied, and
  ``sandbox run preflight`` fails on the ``scoring_hotfixes`` check until the fix is re-validated
  or retired.
- **Dual reported.** A scoring entrypoint scores each row twice, once with every fix off (the raw
  Dojo-pin value, under ``raw_dojo``) and once with the current fixes on (the headline).
  ``scoring_hotfixes`` names the fixes that were on and ``scoring_hotfixes_changed`` the headline
  keys whose value differs, so no number changes without the record saying why.
  A report built on the headline also records :func:`headline_basis`.
- **Recorded in every run lock** (``scoring_hotfixes``: this module's sha256 and each fix's id and
  target fingerprints). A resume refuses a lock whose set differs, and so does the executing
  process; any edit here changes the sha, so a new run locks the new set and an older lock needs
  ``--force`` to re-lock.
- **Tracked upstream.** Each fix names the upstream it belongs to (an llm-dojo-scoring issue,
  D-1 to D-5 filed as Exios66/llm-dojo-scoring#188 to #192, see ``docs/scoring-hotfixes.md``, or
  ``sandbox`` when the defect is in this repository's own scoring code).

Outside a :func:`hotfixed` block every per-row scoring-call fix is off, so a scorer that does not
opt in gets the Dojo pin's behaviour unchanged. The switch is a ``ContextVar``: concurrent scoring
threads never see each other's mode. The other fixes act outside a scoring call and are on whenever
they are current: the run aggregation fixes (SHF-005/006/007/008/011), SHF-010 during truth
preparation (``gold_labels.apply_near_gold``), SHF-009 in the Decisions routing contract
(``decision_backends``), SHF-012 in subclass scoring, SHF-013 in isolated and pipeline subclass
scoring and sorter-arm comparisons, SHF-015's and SHF-019's gate label count, SHF-020's
merger miss type in the gate, SHF-025's gate label count for a schema extension, SHF-035's gate
label count of a core row's requested fields, and SHF-023, which keeps the embedding second signal off the network
on both sides. See ``docs/scoring-hotfixes.md``.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import hashlib
import importlib
import inspect
import json
import logging
import math
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

from mailroom_sandbox import schema_extensions as _schema_extensions

_log = logging.getLogger("mailroom_sandbox.scoring_hotfixes")

_MARK = "_sandbox_scoring_hotfix"
DOCUMENTED_ABSENCE = "schema_documented_absence"


@dataclass(frozen=True)
class ScoringHotfix:
    id: str
    layer: str  # "dojo": corrects the vendored scorer; "sandbox": corrects sandbox scoring code
    targets: tuple[tuple[str, str], ...]  # (module:qualname, sha256 of its source when validated)
    upstream: str
    summary: str


HOTFIXES: tuple[ScoringHotfix, ...] = (
    ScoringHotfix(
        id="SHF-001",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.extraction_scope:applicable_expected_fields",
             "44f03a946787e5fb19ba817fd2df4c22e32afab23c268b93944f9e8d5ee4dd15"),
            ("llm_dojo_scoring.scoring.extraction_metrics:extraction_binary_metrics",
             "a5b4378e11861c07c7218913056f7120c280b7a51f985a27669ab68de76fbd1c"),
        ),
        upstream="sandbox (extraction_scope); Dojo D-1, Exios66/llm-dojo-scoring#188",
        summary="a value predicted on a field the truth documents as absent (gt_presence "
                "schema_documented_absence) is a false positive on every class, not only "
                "corporate_record, and is counted as a hallucination",
    ),
    ScoringHotfix(
        id="SHF-002",
        layer="dojo",
        targets=(("llm_dojo_scoring.scoring.field_scoring:score_name_field",
                  "2858ef5f4d580f3e7f0f2f4ab220d12b423b299072b595bd306bece00c07787e"),),
        upstream="llm-dojo-scoring D-2, Exios66/llm-dojo-scoring#189",
        summary="a name whose tokens are a strict subset or superset of the truth's (after "
                "legal-suffix, 'the', honorific and initial removal) is a partial match "
                "(token Jaccard), not an exact 1.0",
    ),
    ScoringHotfix(
        id="SHF-003",
        layer="dojo",
        targets=(("llm_dojo_scoring.scoring.field_scoring:score_money_field",
                  "25ea35162ccef237c2c7f9aa655c810176305270ac279dcc101c636f1c9b087f"),),
        upstream="llm-dojo-scoring D-3, Exios66/llm-dojo-scoring#190",
        summary="two amounts that state different currencies (code, symbol or name in words) "
                "do not match",
    ),
    ScoringHotfix(
        id="SHF-004",
        layer="dojo",
        targets=(("llm_dojo_scoring.scoring.field_scoring:score_id_field",
                  "4ed5c2db371ebf14f322810f44d6828721e293482a4f9e0badf3bbbcfdbac1c3"),),
        upstream="llm-dojo-scoring D-4, Exios66/llm-dojo-scoring#191",
        summary="identifiers equal once every non-alphanumeric character is removed match "
                "(CLM12345 = CLM-12345)",
    ),
    ScoringHotfix(
        id="SHF-005",
        layer="sandbox",
        targets=(("mailroom_sandbox.eval.runners:_isolated_headline",
                  "60bb19972b6a93aa7979413306c914c037dd1fb384995769e52e657f1747717e"),
                 ("mailroom_sandbox.job.runner:_scored_pairs",
                  "7f917c03e3b9b11a0d56bd2c385e877f15bff91ad645bf221c4f0b1b97e78ce0"),
                 ("mailroom_sandbox.rescore:run_scores", "a4a04eb263e02eb2dddd93a8334f3dd1c52b71b5aa0e5f8ea43ee7729345a0a1")),
        upstream="sandbox",
        summary="a row that errored (timeout, parse failure, crash) scores 0 in the run "
                "headline instead of leaving the denominator (isolated evals, the job-runner "
                "sorter and a rescore's scores.json)",
    ),
    ScoringHotfix(
        id="SHF-006",
        layer="sandbox",
        targets=(("mailroom_sandbox.eval.runners:_isolated_headline",
                  "60bb19972b6a93aa7979413306c914c037dd1fb384995769e52e657f1747717e"),
                 ("mailroom_sandbox.job.runner:_scored_pairs", "7f917c03e3b9b11a0d56bd2c385e877f15bff91ad645bf221c4f0b1b97e78ce0")),
        upstream="sandbox",
        summary="a row with no truth to score is left out of the run mean and counted "
                "(n_no_truth) instead of averaging in as 0 (isolated evals and the job-runner "
                "sorter)",
    ),
    ScoringHotfix(
        id="SHF-007",
        layer="sandbox",
        targets=(("mailroom_sandbox.eval.agents:_score_class",
                  "fc038e9b4d1f9a4b51c0191be894c9f89a7daa88f7cc973a1b3e7797b7fa6004"),
                 # the folding and the answer reading decide which labels match
                 ("mailroom_sandbox.eval.agents:_fold",
                  "c332fba81b273d2b661944556f62bbc6fa6271ae132b6ef38ea5b75a991164e4"),
                 ("mailroom_sandbox.eval.agents:_class_answer",
                  "63b7b99518c62b86292eb7d05deac93cce40123b36a43dffac28dab40e796984"),
                 # the job-runner sorter scores folded labels and leaves no-truth rows out
                 ("mailroom_sandbox.job.runner:_scored_pairs", "7f917c03e3b9b11a0d56bd2c385e877f15bff91ad645bf221c4f0b1b97e78ce0")),
        upstream="sandbox",
        summary="class labels compare case-, hyphen- and whitespace-folded; a row without a "
                "truth class is unscored, not a match; an abstention is its own outcome "
                "(abstain=True, scored wrong, routed to review); the job-runner sorter "
                "folds and leaves no-truth rows out the same way",
    ),
    ScoringHotfix(
        id="SHF-008",
        layer="sandbox",
        targets=(("mailroom_sandbox.eval.agents:_score_verdict",
                  "fffe11dc169fd7a1ff52840d9ae4a2bf8f8952bada93f88d9909c7e39bc58f2e"),),
        upstream="sandbox",
        summary="judge / arbiter / boss rows without a truth verdict are unscored instead of "
                "1.0 for any output, and a judge parse failure scores 0 with parse_error",
    ),
    ScoringHotfix(
        id="SHF-009",
        layer="sandbox",
        targets=(("mailroom_sandbox.decision_backends:apply_question_set_contract",
                  "5126802652669b3987eceb3e33ebc40c4d2c95492c3247e8c26fc0c8e2f25d61"),),
        upstream="sandbox (decision_backends.decide)",
        summary="question set 4.0.0's document_form, abstain, subclass_gate and "
                "truncation_notice keys are applied: an abstention parks the document "
                "(route_to_human), keep_sorter parks when no same-class sorter subclass is "
                "available, and the forced-choice answer is kept under forced_choice",
    ),
    ScoringHotfix(
        id="SHF-010",
        layer="sandbox",
        targets=(("mailroom_sandbox.gold_labels:supersede_interim_gap_fills",
                  "708f35c78dd7bdb9dcdcd69a0102b2d408ec94ddfbf19aa02a57869edc5f0ec2"),),
        upstream="sandbox (owner decision: reviewed gold supersedes interim gap fills; "
                 "data/labels/review/INTERIM_AUDIT.md step 2)",
        summary="a near-gold label supersedes a conflicting interim gate gap fill (not an "
                "original_header fill, which the owner adopted over near-gold); the replaced "
                "interim value is kept on the row under truth_overrides and scored as raw",
    ),
    ScoringHotfix(
        id="SHF-011",
        layer="sandbox",
        targets=(("mailroom_sandbox.job.pair_report:_arm_score",
                  "1b3a8928f5620383dfab186021eb3232b90fdb83b0d2c751ce19c0459d570ac9"),),
        upstream="sandbox",
        summary="a paired A/B report scores a failed document 0 instead of crediting its "
                "partial extraction, and counts the failed documents per arm",
    ),
    ScoringHotfix(
        id="SHF-012",
        layer="sandbox",
        # Phase 2 moved the item dict (with the subclass fields) out of _run_pipeline_doc_once into
        # _pipeline_item, unchanged; both are pinned. Re-validated for Phase 5 part 1, which adds the
        # attempt-history keys (ATTEMPT_FIELDS) to the item and leaves the subclass fields as they were.
        # Re-validated 2026-11-28: the shared-inbox document name (_inbox_name, unique per row) is the
        # only change to _run_pipeline_doc_once; the item and its subclass fields are untouched.
        # Re-validated 2026-12-01: _pipeline_item writes mailroom_src as a logical path (no machine
        # path in run records); the subclass fields are untouched.
        # Re-validated 2026-12-01: _run_pipeline_doc_once queues each document in its run's own inbox
        # directory (_run_inbox); only the queued path changes, the item and its subclass fields do not.
        targets=(("mailroom_sandbox.eval.runners:_run_pipeline_doc_once",
                  "975e23bc43e4253ee4324e66524533437089d67b39e59573a1ed7c034c7289b5"),
                 ("mailroom_sandbox.eval.runners:_pipeline_item",
                  "8fd402214baa65e6da0a7013e441d0fe0783c176ed695444e34504a50af8998c"),
                 ("mailroom_sandbox.eval.scoring:predicted_subclass",
                  "f692ca8d94ccdf8cc04ec35b8a40e3508c4ace9da0c3a5dbc5ab3b521d059451"),
                 ("mailroom_sandbox.eval.scoring:score_subclass",
                  "323799a47d90bc2bc648aac98bf5d218e3e13fcfced074f67efacfaa3c2100ed")),
        upstream="sandbox (the Dojo's pipeline_subclass_match ignores the class: D-5, "
                 "Exios66/llm-dojo-scoring#192)",
        summary="pipeline items record the final sorter/reviewer subclass and score it joint with the "
                "class on the canonical subclass token (normalize_corpus_subclass), not the Dojo's "
                "class-blind raw-string match",
    ),
    ScoringHotfix(
        id="SHF-013",
        layer="sandbox",
        targets=(("mailroom_sandbox.eval.scoring:sorter_subclass_row",
                  "37caf94d1d496885350500ac13164b5c94125ceb3eb7df6b626a974c52649ad0"),
                 ("mailroom_sandbox.eval.scoring:sorter_subclass_scores",
                  "bd8cf8c068f34108b2bca7dfc2eeb0110c4183cbec29797feb791df72d925b9f"),
                 # the pipeline item and run-level subclass scores take the same corrections
                 ("mailroom_sandbox.eval.scoring:corrected_subclass_truth", "27cf68dd20c665c87e7f56948570a3748c7b345435a99de0d60e7114c0dc6cfc"),
                 ("mailroom_sandbox.eval.scoring:subclass_correct", "630d2adcfe049b3b9004dc69854298bfb2415d7a2b4eeedbec21339f40bfbcd5"),
                 ("mailroom_sandbox.eval.scoring:score_subclass", "323799a47d90bc2bc648aac98bf5d218e3e13fcfced074f67efacfaa3c2100ed"),
                 # extraction scoring takes the corrected subclass for its subclass-specific fields
                 ("mailroom_sandbox.eval.scoring:score_extraction_row",
                  "cc13abb2f783e1494da7795a63d3c8b1778bc1aa75a9068eb35100841fb202c5"),
                 ("mailroom_sandbox.job.gate_causes:_field_scores",
                  "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
                 ("mailroom_sandbox.job.gate_causes:_labelled_extraction_pair",
                  "5a00deb3d4d15bcc5d70cd68cf13e210477689034b7c15eaed165273b89eade2"),
                 # the reviewed truth corrections are part of what the fix scores against
                 ("file:data/labels/review/subclass_corrections.jsonl",
                  "54ed3c7bf4472ac2bac31e0736f83e5f1c43ce9367422b630957590b2c183ec5")),
        upstream="sandbox (isolated sorter / sorter_reviewer runs scored doc_type only; reviewed "
                 "subclass corrections in data/labels/review/subclass_corrections.jsonl)",
        summary="isolated sorter and sorter_reviewer runs score the subclass joint with the class on the "
                "canonical subclass token (subclass_scored, subclass_match, subclass_by_class); a reviewed "
                "subclass correction replaces the Hub truth for subclass and unit scoring, and for the "
                "pipeline's per-item subclass_correct and run-level subclass scores (SHF-012 side), the "
                "Hub-truth figures stay under raw_dojo and the corrected documents are counted "
                "(subclass_corrections_applied); extraction scoring and the gate's lowest-field diagnosis "
                "score a corrected document on its reviewed subclass (subclass_corrected), the raw side on "
                "the Hub subclass",
    ),
    ScoringHotfix(
        id="SHF-015",
        layer="sandbox",
        targets=(
            # the seam that strips intent_source, so the Dojo suite never sees a heuristic label
            ("mailroom_sandbox.eval.extraction_scope:applicable_expected_fields", "44f03a946787e5fb19ba817fd2df4c22e32afab23c268b93944f9e8d5ee4dd15"),
            ("mailroom_sandbox.eval.scoring:score_extraction_row", "cc13abb2f783e1494da7795a63d3c8b1778bc1aa75a9068eb35100841fb202c5"),
            # the Dojo's label policy decides which Hub labels are stale, and what it calls is pinned too:
            # a function by its source, a constant by its value (a refresh or SANDBOX_DOJO_SNAPSHOT that
            # changes one of them makes the fix stale). A live monkeypatch of a function is not source
            # drift and is not seen. tests/test_scoring_hotfix_fingerprint.py walks the call graph and
            # fails when a callee is missing here.
            ("llm_dojo_scoring.schemas.corporate_record_schema:_keywords", "a651ec0dc05054218d9ad7e47bcb1dfd9ed9f8606062095ce29cec40b764d440"),
            ("llm_dojo_scoring.schemas.correspondence_gt_audit:_keyword_list", "86679982c9b3fca87449aa953b8a7f3ab1a5b3e6aaa0628febd4c25f01b012ce"),
            ("llm_dojo_scoring.schemas.correspondence_gt_audit:_norm_token", "3250fe41754b808b2ebeafb264b42d6a84822a1451494da87daf451a9281438d"),
            ("llm_dojo_scoring.schemas.correspondence_gt_audit:is_templated_subject_matter", "13c32d90add368aa1428a526c0647c8000f153085eb30c0837a2bdb32bea1a98"),
            ("llm_dojo_scoring.schemas.correspondence_gt_audit:metadata_keyword_kind", "e50d0a4959fe4891083fbf64a9c134921b2274f4f71db8c54a77f2a6acbebd66"),
            ("llm_dojo_scoring.schemas.gt_metadata:is_empty_value", "2ce53a21d97504cd3d23be843be571f270e7dfaa0c4e806c15f6feeedfcbe0cf"),
            ("llm_dojo_scoring.schemas.gt_metadata:parse_gt_fields", "2110f6425b2a6a2fe9dcedf40215c629e481d9e7e9839cd4b7fe090eebe007bd"),
            ("llm_dojo_scoring.schemas.gt_metadata:parse_json_container", "7659a64ece4fa57f9b88caa33744e0aa2b90a845d2e24ab9f759df0a2b0d7885"),
            ("llm_dojo_scoring.schemas.label_policy:_class", "45d438fc79c5f28cda61df07b3aedd2c7aa25277523ceda6e2b743d7867ba9d6"),
            ("llm_dojo_scoring.schemas.label_policy:_corporate_stale", "65de264759beb5b282dc79cbe69d2dc1a5c3fdba7a5ae52ca83a1526d7d0fe6c"),
            ("llm_dojo_scoring.schemas.label_policy:_correspondence_stale", "af434deecfe68e0153549d06011e14220217ea9605f7c7010bac0f7040f92990"),
            ("llm_dojo_scoring.schemas.label_policy:_fields", "1330ec0d50c6e371283a5c9d18675abe5136742ffb3ba4ffbc0d6680265d41f1"),
            ("llm_dojo_scoring.schemas.label_policy:stale_hub_labels", "3e8141ca126dcf8df58defa78e18f0f1a35ee833cfe53c0d9828333b7301fdbd"),
            ("value:llm_dojo_scoring.schemas.corporate_record_schema:_CIK_KEYWORD", "b1f91ef1f1f428b9abaee509679408bc66032a725c57399978514e89acf1114f"),
            ("value:llm_dojo_scoring.schemas.corporate_record_schema:_ID_KEYWORD", "72cb0568e72cbff1ac05e07a287146a167e2a205896716de6111af98b6e07fb2"),
            ("value:llm_dojo_scoring.schemas.corporate_record_schema:_TEMPLATE_MARK", "928549eb271fe98a6f8c6cae549c63684e262f38eb182ff191fe0532529dfe71"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_COMMUNICATION_TYPES", "59c43d6a5942ff13a11cc71b1538dcbe603c29db8da3854985bfdce78e02e72c"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_CONTENT_LIKE_FOLDERS", "cf7c116d050f34ff98ca388870da85ccd59b34bab20d0d9211d02514f007fffc"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_DATE_OR_TIME", "c8415f3aef32a226981c44bb4c985aa62e9b2a0f0ec6aa63df8aa88c03e5ef58"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_EMAIL", "750d61faddfa542c367f4cc505c9dced6846b9ae488eaef30346899c00df9575"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_FOLDER_NAMES", "4b48410321f98f66b09562e0bd8898368f16a92a8c95338d960ea617814d4f2f"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_MAILBOX_ID", "5e92ca8075beb1a6eb7be6d695dab38913c868c1e8907a5b8aad40b858b73d23"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_SNAKE_TOKEN", "a7cf2b12dd54a86bb54dab12dbeeb0a834225dd1f9ef80921a27e3d0261620fd"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_TEMPLATE_FRAME", "1ee500b686d47bad993ce9f84e37ce0a2a15bb97eadc6c6026475d7dedf9ba0e"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_TIMESTAMP", "f1649d013d3d3c075f889fbeb709f03383f67a740e5bbbbe4bc4ee564319adf7"),
            ("value:llm_dojo_scoring.schemas.correspondence_gt_audit:_TOPIC_KEYS", "0968d3d06ffcbeb417935bc920c2c03c8a8064e203d47aba3ef1b9eb74babed0"),
            ("value:llm_dojo_scoring.schemas.gt_metadata:_NULL_TOKENS", "bf830f6ef10243a290dd314059c18cf88f3e63dbbfffb0596141e0305a9575c1"),
            ("value:llm_dojo_scoring.schemas.label_policy:_CLASS_STALE", "12804f1a0436320192b191eb25de0fdb78f9618c2fc3a9345702ce46b428a8a9"),
            ("llm_dojo_scoring.schemas.label_policy:drop_stale_hub_labels", "b6a53e1612a658f6a9a1d25f0a386a02a968f9aed304aaeb841a0cb4f963211c"),
            # the gate counts toward min_labelled only the labels the headline scores
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
        ),
        upstream="sandbox (the sandbox seam bypasses the Dojo label policy, llm-dojo-scoring #164 / #171 / "
                 "#94, shipped in the pin as label_policy.drop_stale_hub_labels)",
        summary="the headline drops the Hub labels the Dojo's label policy calls stale (a heuristic intent; "
                "templated correspondence and corporate subject_matter / metadata keywords) from both sides, "
                "so a correct answer is not scored against a template; an overlay keeps a heuristic intent "
                "(a reviewed intent leaves intent_source heuristic) and does not keep a value the policy "
                "still calls a template or metadata keywords; a corporate title that is exactly one keyword "
                "of the other is dropped too; the dropped fields are named (stale_hub_labels); the gate "
                "does not count a dropped label toward min_labelled",
    ),
    ScoringHotfix(
        id="SHF-016",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            # the Dojo reader decides the row's labeled universe; a refresh that changes it
            # makes the fix stale
            ("llm_dojo_scoring.pipeline.sandbox_scoring:gt_categories", "fe6ed3ae11a363c4da325c197442db393bbc052bb6ec3707cd1b263d48feb716"),
            ("llm_dojo_scoring.pipeline.sandbox_scoring:score_cuad", "8c30a637efbf0139bd12bf6283dff62507223ce7e8d90183692854d16a07f106"),
            # the gate counts such a row's field labels toward min_labelled and diagnoses its misses on
            # fields, as the headline scores it
            ("mailroom_sandbox.job.gate:cuad_unlabeled", "60e0455a4d18a7acb3d5d90dc202aa924671f31dfb96db7e9986a2b2c3f5f433"),
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
            ("mailroom_sandbox.job.gate_causes:extraction_miss", "e5483001edd43c3088fdd042a21c2f0f6577eaa0cd21ef551720eee8acddf4b2"),
            ("mailroom_sandbox.job.gate_causes:primary_cause", "102ee1a657ef0a1e4a67cd2a259758ab1ff6d0fcc622a86108ed67a130f4de42"),
        ),
        upstream="sandbox",
        summary="a contract row whose CUAD label map names no category keeps the suite field "
                "headline (the reviewed interim / near-gold field labels merged at truth prep "
                "stand in where the Hub supplied none) instead of the empty-universe CUAD F1 "
                "that left the row unscoreable; the row is marked cuad_unlabeled and the "
                "raw side keeps the Dojo pin's None; the gate counts such a row's field labels "
                "toward min_labelled and diagnoses its misses on fields",
    ),
    ScoringHotfix(
        id="SHF-017",
        layer="dojo",
        targets=(("llm_dojo_scoring.scoring.field_scoring:score_name_field",
                  "2858ef5f4d580f3e7f0f2f4ab220d12b423b299072b595bd306bece00c07787e"),),
        upstream="sandbox",
        summary="an email address and a personal name are the same contact when the address's "
                "local part, or the name written before an Exchange path, has the same name "
                "tokens as the other side (John.Arnold@enron.com = John Arnold; "
                "Randy Rice/OTS/Enron@ENRON = Randy Rice); a different person stays a miss, "
                "and a name that only shares a token stays the partial match",
    ),
    ScoringHotfix(
        id="SHF-018",
        layer="sandbox",
        targets=(
            # the drop lookup takes the canonical subclass token (raw CUAD spellings found no list)
            ("mailroom_sandbox.scoring_hotfixes:subclass_dropped_fields", "eb590799323295721a85e2ad33e1bacc8f561cb4ab11a762db05e904395f5489"),
            ("mailroom_sandbox.scoring_hotfixes:_schema_subclass", "b5c9569286ad0b49d447ab73826a881ec183b87a7c49892091a185465777aea1"),
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once",
             "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.job.gate_causes:_field_scores",
             "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            ("mailroom_sandbox.job.gate_causes:_labelled_extraction_pair",
             "5a00deb3d4d15bcc5d70cd68cf13e210477689034b7c15eaed165273b89eade2"),
            # only the field lists it reads: a registry rebuild that moves registry_sha256 alone keeps the pin
            ("file:config/extraction/subclass_extraction_fields.json#classes",
             # Domain review: guide-only delta; field lists/types and Dojo ownership stay unchanged.
             # 2026-11-30 contract runtime-field alignment: guide text for six contract and five
             # merger fields only; every subclass's add/drop lists are identical. The contract
             # effective_date guide then drops its dated-as-of fallback: guide text only again.
             # 2026-12-01 merger agreement_date extension: each merger subclass gains that add and
             # its guide text; every drop list (what this fix reads) is identical.
             # 2026-12-01 judge field definitions: corporate record_type/intent guide rows and the
             # merger effective_time guide text; every add and drop list is identical.
             # 2026-12-01 contract party/signer conventions: guide text for contract parties and
             # signatories only; every add/drop list is identical. Then the appended-instrument
             # signer ruling: contract signatories guide text only again.
             "8d2cbac925eace85c67a180dfa2745ecc80640cd4b05b7e791665b288a5f8e8d"),
        ),
        upstream="sandbox",
        summary="scoring uses the subclass's extraction schema: a field the schema drops is "
                "not a miss or a false positive when the two sides disagree, and a field both "
                "sides agree on keeps its credit; an insurance supporting_documents or keywords "
                "item the claim does not contain as its own words, and the prediction does not state, is not "
                "present on that claim; the raw side keeps the class-schema score and the "
                "omitted fields are named",
    ),
    ScoringHotfix(
        id="SHF-019",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:score_extraction_row", "cc13abb2f783e1494da7795a63d3c8b1778bc1aa75a9068eb35100841fb202c5"),
            # the gate counts toward min_labelled, and scores fixes against, only the labels the headline scores
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
            ("mailroom_sandbox.job.gate:_fix_accuracy", "fbc36bf451f3019473f247a14dee57ebce751ca79ba6ead0fe2f032b30fe4756"),
            # the lowest-field diagnosis skips what the headline leaves out
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            ("mailroom_sandbox.job.gate_causes:_labelled_extraction_pair", "5a00deb3d4d15bcc5d70cd68cf13e210477689034b7c15eaed165273b89eade2"),
            # the reviewed original_header labels are what the fix checks against the text
            ("file:data/labels/review/interim_reviews.jsonl", "90e7b77772026503bff9b53ed6aa24d9e57c5d5f804f3e0c604d44a12f2ec38c"),
        ),
        upstream="sandbox (the cleaned corpus text drops the Enron email header that the interim overlay "
                 "restores as truth; retires when the pinned corpus revision writes the headers back)",
        summary="a correspondence sender, recipient, additional_recipients or communication_date whose truth "
                "is still the reviewed original_header label, and whose header line, header value and label "
                "value all appear nowhere in doc_text, is left out of truth and prediction on the headline "
                "(presence pending_annotation) and named under header_unseen; the raw side keeps it; the gate "
                "does not count it toward min_labelled, score a fix to it, or name it the lowest field",
    ),
    ScoringHotfix(
        id="SHF-020",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.eval.scoring:merger_schema_labelled", "022fb9144da12dc530836d71e5496f8c4066aad3a8adf25a174ce2df503fe96f"),
            ("mailroom_sandbox.scoring_hotfixes:drop_disagreed_fields", "493d6426488f9aecc66c17a740e3987fc75067c6f001d77efbbf29bf1a7dd0b7"),
            ("mailroom_sandbox.scoring_hotfixes:drop_maud_field", "ed36be979a5ecedbfc03bd8df51caadeed65bff04fd76c724ece5df1c38bbddb"),
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
            ("mailroom_sandbox.job.gate_causes:extraction_miss", "e5483001edd43c3088fdd042a21c2f0f6577eaa0cd21ef551720eee8acddf4b2"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            ("mailroom_sandbox.job.gate_causes:_labelled_extraction_pair", "5a00deb3d4d15bcc5d70cd68cf13e210477689034b7c15eaed165273b89eade2"),
            ("file:config/extraction/merger_tables.json#subclass_drop", "650692427935cdc7714802ab225f4c1556a445e003a61f21e58f8f466d63044f"),
        ),
        upstream="sandbox (rc.11 labels the merger entity fields; the MAUD headline hid that score)",
        summary="a merger row that labels a subclass entity field (the 16 entities plus "
                "merger_consideration, and the agreement_date extension while SHF-025 is current) keeps the suite score of that subclass schema as the "
                "headline, without maud_clauses (maud_accuracy stays beside it, so MAUD is not "
                "scored twice) and the raw side keeps the MAUD headline; the gate counts "
                "that row's entity labels; an amount field the subclass drops (exchange_ratio on all_cash, "
                "per_share_cash_amount on all_stock) is not a miss or a false positive when "
                "the sides disagree; a row with only MAUD labels still uses the MAUD headline; "
                "the gate diagnoses a labelled-schema miss on the lowest field",
    ),
    ScoringHotfix(
        id="SHF-021",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.eval.scoring:contract_schema_labelled", "971c91c09c1a326b8ed8d2003a3606729f13f60ae0ceaad0777c03a6d24bf4a8"),
            ("value:mailroom_sandbox.eval.scoring:CONTRACT_SCHEMA_FIELDS", "d866acf613d4bac841681ea541c23036a290a880dd81454d69e942f89a077343"),
            ("mailroom_sandbox.scoring_hotfixes:drop_cuad_fields", "8de48f38cbdd359f2b3ec154158900a1870a7165005354df3782acd2aff411a2"),
            ("value:mailroom_sandbox.scoring_hotfixes:CUAD_KEYS", "55788fc4a60cee3fc1a287c02048038af58458056b3140efa61a50825c6202de"),
            ("llm_dojo_scoring.pipeline.sandbox_scoring:score_cuad", "8c30a637efbf0139bd12bf6283dff62507223ce7e8d90183692854d16a07f106"),
            ("mailroom_sandbox.job.gate:unit_scored", "6a2f26efcad47ec9255c01c00b33d8751aa195204bfcfd1180616854a3bdc353"),
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
            ("mailroom_sandbox.job.gate_causes:extraction_miss", "e5483001edd43c3088fdd042a21c2f0f6577eaa0cd21ef551720eee8acddf4b2"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            ("mailroom_sandbox.job.gate_causes:_labelled_extraction_pair", "5a00deb3d4d15bcc5d70cd68cf13e210477689034b7c15eaed165273b89eade2"),
        ),
        upstream="sandbox (rc.13 labels the contract entity fields; the CUAD headline hid that score)",
        summary="a contract row that labels an entity-schema field (the 15 suite fields other "
                "than cuad_clauses and cuad_family) keeps that suite score as the headline, "
                "without cuad_clauses or cuad_family; cuad_presence_f1, precision and recall "
                "stay beside it where CUAD has gold, read from the unscoped prediction; the raw "
                "side keeps the CUAD headline; a CUAD-only row still uses CUAD F1; the gate "
                "counts that row's entity labels and diagnoses a miss on the lowest field",
    ),
    ScoringHotfix(
        id="SHF-022",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.scoring_hotfixes:fold_distinct_jurisdictions", "2f440f0261420163291a67a77add1d4669a75054935a43a20a5f0ddfaff45684"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            ("mailroom_sandbox.job.gate_causes:_labelled_extraction_pair", "5a00deb3d4d15bcc5d70cd68cf13e210477689034b7c15eaed165273b89eade2"),
        ),
        upstream="sandbox (the subsidiary_list schema asks for distinct jurisdictions)",
        summary="subsidiary_jurisdictions is scored as the set of distinct jurisdictions: "
                "a repeated copy of the same jurisdiction is not a false positive; the raw "
                "side keeps the repeated list",
    ),
    ScoringHotfix(
        id="SHF-023",
        layer="dojo",
        targets=(
            ("llm_dojo_scoring.scoring.field_scoring:_EmbeddingMatcher._load_remote", "be59789f254cf478e58c1f9fd0620de050fb70221d92ec0dff68d805f3cf6706"),
            ("llm_dojo_scoring.scoring.field_scoring:_EmbeddingMatcher._embed", "9e1026e7223117c8f32d5b8e118667907de8963d78993755f8075dbee9c05c6b"),
            ("llm_dojo_scoring.scoring.field_scoring:_EmbeddingMatcher._load_local", "a97a892ae0378308a4de15c2864f1cc4b6bf537a11bf68f8a3fc5000e84c11f0"),
            ("mailroom_sandbox.scoring_hotfixes:_install_offline_embeddings", "5bd250d95901396b8dbb588a713a420d888dcd3c0095602b8b6ee412e4bc8f62"),
        ),
        upstream="llm-dojo-scoring#193 (field_scoring's embedding second signal falls back to OpenRouter "
                 "embeddings whenever OPENROUTER_API_KEY is set)",
        summary="scoring never calls a remote embedding service: the embedding second signal uses "
                "the local sentence-transformers model when it is installed and its weights are cached "
                "(never downloaded), and is otherwise off, "
                "on both sides, so a live run scores what an offline rescore or gate scores and no "
                "unbudgeted embedding call reaches OpenRouter",
    ),
    ScoringHotfix(
        id="SHF-024",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.scoring_hotfixes:credit_cuad_span_durations", "d528412895fa6b13400bc25bdbed1f29a28af0bc862c99a3a04fa3913dc5b755"),
            ("mailroom_sandbox.scoring_hotfixes:_span_tokens", "6789cefbcacf2364ae5694bc076aa36161eceb73bc27efa44b7df1dbd84c9536"),
            ("mailroom_sandbox.scoring_hotfixes:_first_duration", "80ed6b3aa567df8a9be5f4c516d0570ee7a891f4d08c6c4d5ff1a3bd461eec68"),
            ("mailroom_sandbox.scoring_hotfixes:_renewal_duration", "48482486837fe8fc691841782dd1339fdc1a8e9af0d51b800dd55dea970386d8"),
            ("mailroom_sandbox.scoring_hotfixes:_contains", "c03a2da6a2b078becf39db3a8928f07f823cdd8079c0068cc3467866fef6b832"),
            ("value:mailroom_sandbox.scoring_hotfixes:CUAD_SPAN_DURATION_FIELDS", "f98ea25bbb3dab27486acc9ca0f4b415023ba400d492aac1b1f4e7c4508db5ab"),
            ("value:mailroom_sandbox.scoring_hotfixes:_NUMBER_WORDS", "84bcdc5dc0bfce33c018ae18df327d549102c98b0f44e98e6299aa5facb22699"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PAREN_NUMERAL", "51bd63d9c7c72ed39f8831b8c732572214ee159826a6caf74c9c9e402d3e2a43"),
            ("value:mailroom_sandbox.scoring_hotfixes:_DURATION_UNIT", "e3b3b0bd4b8d434b541c81825f1fe7462a9bf69e1634a02b48e798aa59969905"),
            ("value:mailroom_sandbox.scoring_hotfixes:_RENEWAL_CUES", "ba4969e4c81c128b7e0ba88d6537c355503e54ff6c51aef35a62ed76214a00c9"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
        ),
        upstream="llm-dojo-scoring (CUAD-derived term_length and renewal_terms truth is the clause span, "
                 "scored as free text against a duration)",
        summary="a contract term_length or renewal_terms whose truth is the CUAD clause span is a match "
                "when the span states the prediction (its words in order, number words and digits "
                "folded, '(5)' numerals dropped; a term's first duration must be the span's first); "
                "the raw side keeps the free-text token overlap; the gate diagnosis does the same",
    ),
    ScoringHotfix(
        id="SHF-025",
        layer="dojo",
        targets=(
            # the pinned merger schema the extension is added to: stale when the Dojo ships the field
            ("value:llm_dojo_scoring.schemas.maud_schema:MergerAgreementExtraction", "9438ba6f50549423b23f875349b5293a7868f837f6078bc665f6fdc3981982c8"),
            ("value:mailroom_sandbox.schema_extensions:EXTENSIONS", "299f5be61d92afd12cdccc50780738e6763fce26b108a6a3eda5f358672bab5a"),
            ("mailroom_sandbox.scoring_hotfixes:score_schema_extensions", "8c527aa5253f033ce8b03832ff3be84cac66569c9693daa4aa09b35bfeeca2e2"),
            ("mailroom_sandbox.scoring_hotfixes:drop_schema_extensions", "161a84212cf58fcee853ce30f914bfcb4edcf322e1c0ff2dd50453a3f589fd41"),
            # the per-row request record: written at extraction set-up, stored on the result, read by
            # the scorer and the gate (legacy rows without it fall back to the key's presence)
            ("mailroom_sandbox.scoring_hotfixes:requested_extensions", "454a25e494053736b425e072d09eb07e7f615863186f98ecca3248a6f1dcd242"),
            ("mailroom_sandbox.subclass_extraction:_record_extensions", "51ad9bf5a0df01d59c352bd822a72e57a327ea132d6f24e90fd0f2751d908f52"),
            # re-pinned 2026-12-01: a provider-outage park now raises before the record is copied (no scored row);
            # its docstring then states that a real outage is not restarted within the run (no logic change)
            ("mailroom_sandbox.eval.runners:_run_pipeline_doc", "8ac451cfa4337b38bf279a02cdeb57871a56c09f72bacfa848e9dc91a81a7dbe"),
            # re-pinned 2026-12-01: it also asks for the per-field scores items.jsonl now stores
            ("mailroom_sandbox.eval.runners:_score_pipeline_extraction", "c64d36b32a8ef3282bc45fdb834579f4c104b777333088a95d6be1c58dee32a1"),
            ("mailroom_sandbox.job.gate:scored_extensions", "de7c0d1a17629e67e3a3c57062d4c0461ed4bdddae82bd7be018cf34db01b506"),
            ("mailroom_sandbox.job.gate:unit_scored", "6a2f26efcad47ec9255c01c00b33d8751aa195204bfcfd1180616854a3bdc353"),
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
            ("mailroom_sandbox.eval.extraction_scope:_allowed_fields", "c4d3ba5c66d4ca2bd8ffc3ebc89e8c1e93a5476146d15a94e65bd3e6c0fbb72d"),
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.eval.scoring:merger_schema_labelled", "022fb9144da12dc530836d71e5496f8c4066aad3a8adf25a174ce2df503fe96f"),
            ("mailroom_sandbox.job.gate:scored_fields", "aba2ed7339b822b9a2082787fef3752fa781458482d9a204d65308bca6eee6cb"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
        ),
        upstream="Exios66/llm-dojo-scoring#194 (MergerAgreementExtraction v3: agreement_date, a date "
                 "field after signatories; docs/gold-labels/MERGER_AGREEMENT_DATE_SPEC.md)",
        summary="a merger agreement_date (a sandbox schema extension the Dojo pin does not carry) is scored "
                "as a date field on the headline where the truth labels it (a value or a documented "
                "absence) and the extraction was asked for it, as the stored result's "
                "schema_extensions_requested record says (a requested key a later stage dropped is a miss; "
                "a row written before the record infers the request from the key's presence); a row without "
                "the label, and an extraction never asked for the field (named under subclass_unscored), "
                "score as before; a row labelled only on it counts as schema-labelled where it is scored; "
                "the gate counts and diagnoses the label only where the headline scores it; the raw side "
                "drops the field from both sides, as the pin's schema does",
    ),
    ScoringHotfix(
        id="SHF-026",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.scoring_hotfixes:apply_subclass_score_scope", "96918fa8ee71019900c4b358bc32b37cf10e6f5775a81b296210c5f714150fc2"),
            ("mailroom_sandbox.scoring_hotfixes:drop_off_schema_truth", "0180e86260e29c08a8acf8d6d52c904fdbb993f428fca26fec43903640df22cd"),
            ("mailroom_sandbox.scoring_hotfixes:subclass_off_schema_fields", "91ce0494597b1e1af5e20fba11fd0cf7598b4aa3690c31f7eacfdaa07be48b6f"),
            ("mailroom_sandbox.scoring_hotfixes:_subclass_extension_fields", "7cb90e65012d7fd653e063468fd6efb306596422ce43db1951e9dfcf5bfb10ee"),
            # a sandbox schema extension of the class (SHF-025) is inside every subclass schema
            ("value:mailroom_sandbox.schema_extensions:EXTENSIONS", "299f5be61d92afd12cdccc50780738e6763fce26b108a6a3eda5f358672bab5a"),
            ("mailroom_sandbox.scoring_hotfixes:_schema_subclass", "b5c9569286ad0b49d447ab73826a881ec183b87a7c49892091a185465777aea1"),
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            # 2026-12-01 judge field definitions, contract party/signer conventions and the
            # appended-instrument signer ruling: guide text only, every add and drop list is identical
            ("file:config/extraction/subclass_extraction_fields.json#classes", "8d2cbac925eace85c67a180dfa2745ecc80640cd4b05b7e791665b288a5f8e8d"),
            ("value:llm_dojo_scoring.schemas.corporate_record_schema:SUBCLASS_SCHEMAS", "c69494d2b7ee4a5dec914903330b6864bdc5ebe5e5f9028df1e05c4e3bdb2a8f"),
            ("value:llm_dojo_scoring.schemas.corporate_record_schema:CORE_FIELDS", "ce43e7fd6350ba933aaec68121bb72bfb6c4b4fdb5b9ea7f5d2f5cc266f18eac"),
        ),
        upstream="sandbox (catalog labels a reviewed subclass correction left outside the document's "
                 "schema; the staged cut already leaves them out)",
        summary="a label on a field another subclass of the class adds, which the document's (reviewed) "
                "subclass schema does not offer, is not truth: it leaves both sides of the headline and is "
                "named outside_subclass_schema (not a miss, false positive or hallucination); a missing, "
                "unknown or other subclass keeps every field; the raw side and the gate diagnosis follow "
                "the headline and the Dojo pin respectively",
    ),
    ScoringHotfix(
        id="SHF-031",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.scoring_hotfixes:credit_free_text_facts", "fbd89b0d65914831c7398879140d6cf19524b5942ddaf7cd752cb957dfe6217c"),
            ("mailroom_sandbox.scoring_hotfixes:_text_facts", "b10e109d142a21d353657e0cfe8f42090b550f78da233cd2762cfcf30ff09081"),
            ("mailroom_sandbox.scoring_hotfixes:_fold_fact_numbers", "46e7df98bc743e747ed7bf30e75c756c75364c4d9f9395158d29f0dd1ab16b09"),
            ("mailroom_sandbox.scoring_hotfixes:_number_phrase_value", "053a1e66868af293cc83921274b8163ee60291f94a0c58bcb96d51c1f3b5c4e7"),
            ("value:mailroom_sandbox.scoring_hotfixes:FREE_TEXT_FACT_FIELDS", "442d16dacfe71f74aed19b329a96c067f66670907ed3d31119828c11024d9d1b"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_NUMBERS", "bdf53db2d20394d7b7ef42418e88796212f5faf8c81a7990afc7075eafa792e8"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_MONTHS", "e8d33f8c942c3286de1d151270ffd86a32d6efdfaae3febde127c1bf595c6bb9"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_UNITS", "ade374e2630748b341819166d90298647c34d9b1a5248b1ada470d6e80258e72"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_SCALE", "91b097cf80a7b21928a8012f8abfb8d48b11c17d73273a0903c73e558fecae01"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_PHRASE", "c67601a93a6a8a3d1209d0032ffb615de946eeff51b9a828165f289676170cb7"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_WORDS_THEN_NUMERAL", "80f6a1d62c7ff765c1a0572ce2979f84bf048224dc08b48a79ed9818ec13ba09"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_PAREN_NUMERAL", "15a2a008dfa3a0bd40f9790853fbd0e246bd4fc97b23ba21ff2bd894e6052ae8"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_DATES", "458cc7a177050a3f5bcefeca3bb5049caeb9c3669072de5b7abdd62ca76db08e"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_DURATION", "2c181601a4f95787620d4c205fc280ef2f27a6fa0e8af16b720d80418e5223ac"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_PERCENT", "5a620e9ec19f72411dba3ca8d67410aff3d7daf9c865508971b09ffdd612ed23"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_MONEY", "f9b2bc84a5d6788ff8f55512249921cdf0e5fbe8c5bdcd90a233f3e2a01023ba"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_IDENTIFIER", "e222a589e5baa0788f6bf10fe7082c569b3a8812e559613c7779bca831e6fd85"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_NOT_IDENTIFIER", "00cde73a76183214fba058d17c46edb45b256103e28070aa0faf97456a747be0"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_IMMEDIATE", "582031e3fe11cb5dc3825955df88c35ec6017a45e30de294867fa176b66f276c"),
            ("mailroom_sandbox.scoring_hotfixes:_text_triggers", "aafd965d449d2c9c64c5be573a68db97b96ef994d62beac94ef25e3395bc0fcd"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_TRIGGERS", "795c2436945a82632188c9cb1905a66f0cf8c9ecd8b120531a7ec72703569e7a"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_FIELD_TRIGGERS", "20f72b31d64d69d0343bc21a2c3124bf8440fa9666745d4a6f8f1de1a17400a3"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_FRACTION", "909271d9f062b4710b782d667b41a9d77c56b8a5f3d520ca092b3ee7c8abdaf5"),
            ("mailroom_sandbox.scoring_hotfixes:_reference_facts", "1a922c5ee90a0f787888a1cbeb977c5a0555d947e57ff3fe35c9d9e84cd2a2d6"),
            ("value:mailroom_sandbox.scoring_hotfixes:REFERENCE_FACT_FIELDS", "219852c1ab369ad35ad336a25672dd0daf68a11e11a2b0c3172d4762866c769b"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_REFERENCE", "3b0d9609cec57bf74c5d35c71da2d59e65f2eaa0f51e2bca806f3344a3de236c"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FACT_REDACTION", "428ab33197361f3167267061ecd4974823404fb32cb831eafc8ee6e83381daa0"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
        ),
        upstream="llm-dojo-scoring (free-text clause truth scored by token overlap against a prediction "
                 "that states the clause's facts)",
        summary="a contract payment_terms, termination_notice_period, term_length or renewal_terms, or an "
                "insurance damages_description or subject_matter, is a match when the truth states at least "
                "one fact (a date, duration with its business/calendar qualifier, percentage, dollar amount, "
                "fraction, identifier or immediate trigger; number words and '(30)' numerals folded), the "
                "prediction states all of them and every trigger the field's truth names (the invoice, "
                "quarter or effective date a payment runs from, a breach, convenience, insolvency or "
                "renewal notice, an automatic, mutual or optional renewal), and no more than three times as "
                "many facts; truth without facts keeps "
                "the Dojo score; runs after SHF-024; the raw side keeps the token overlap; the gate "
                "diagnosis does the same",
    ),
    ScoringHotfix(
        id="SHF-032",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.scoring_hotfixes:pair_amended_provisions", "f13e4be989c8692d3b32aa4afbe8bfbf65987916e74cb890cb0049c533bccfaf"),
            ("mailroom_sandbox.scoring_hotfixes:_same_provision", "fd3e4d3c81aaa856201186e64b4f4d84e234f843f59dbaae12a84f223e745838"),
            ("mailroom_sandbox.scoring_hotfixes:_provision_reference", "9ad5c71de76313433cdb4bb46769bc8cb63feca1daf85d1cbb1e087414f9d980"),
            ("mailroom_sandbox.scoring_hotfixes:_provision_counts", "37e85a497fecb98925eab7664459d92252d977d9290939d420b4bac6ce3a5f4c"),
            ("mailroom_sandbox.scoring_hotfixes:_provision_number", "de514b2fbfb884daa0a3766a5472e6fe9d17a2b0f54eec2247bae5a27c25f122"),
            ("value:mailroom_sandbox.scoring_hotfixes:PROVISION_REFERENCE_FIELDS", "82909e31d78fa9d767aa61be423aa869cb3dc8f2640805e003a1ba13e9bc3e32"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_ROMAN", "0b8d810fd68bc7d66c3989a6ee9e5e01bc231f3bccda4ec8ee764f87c1bbe932"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_CARDINALS", "5bc67eac55fc28f44875a24863ec51f65314ca8e05ab41e5fecf149e6ec0ce90"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_ORDINALS", "c1017ec9201e40be97832de179c419ee0a261700c310208e06ab615a3ef4ed96"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_ARTICLE", "2a003d87489e34241ebaa13422f725761bd8f6e7df0ccd29170a160901aeeb5b"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_ORDINAL_ARTICLE", "0143f81838a9b1afbd16b3162371730aee091686dc6b9a25aba943dae3b5c230"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_SECTIONS", "4e21c08a49026ca2e0665c0ee6b6d6994db4c53d7e948179c868dd109b39848c"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PROVISION_COUNT", "24186d425323ff6574d527fe77e21f8d90079a7c71e35150f96bd4a21a7cd6f1"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
        ),
        upstream="llm-dojo-scoring (amended_provisions truth is the operative preamble, its own example "
                 "form, scored by token overlap against a provision-and-change item)",
        summary="a corporate amended_provisions item that names the truth item's article (digits, Roman "
                "numerals, number and ordinal words folded), the same section where both state one, and "
                "every share count the truth item states is paired with it one to one and scored as that "
                "item, only on a whole match (every truth item pairs and no predicted item naming another "
                "provision is left over); otherwise the Dojo score stands; the raw side keeps the "
                "token overlap; the gate diagnosis does the same",
    ),
    ScoringHotfix(
        id="SHF-033",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.scoring_hotfixes:strip_party_roles", "465d5e4760cac59613b45c3a2ab14987672c692e6b870b0fecc4e0b6b4aefd1e"),
            ("mailroom_sandbox.scoring_hotfixes:_party_key", "277e4580edff5f2242fd5a8040b230fdc8a33cd739509bca24caed6b40248aea"),
            ("value:mailroom_sandbox.scoring_hotfixes:PARTY_ROLE_FIELDS", "339240723fd42adcdf8158e501ff59666eeb8086008f8481750f658a7ccd7395"),
            ("value:mailroom_sandbox.scoring_hotfixes:_PARTY_ROLE", "6c317897c7bb94a3539c2092b6b3c9ff4bf3705f5bed928e50a91ae9469b08f4"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
        ),
        upstream="llm-dojo-scoring (a party item compared as a whole string, so a trailing role "
                 "descriptor makes a correct name a miss and a false positive)",
        summary="a contract or merger parties item '<name>, as <Role>' (capitalised role words) whose name "
                "equals a truth party, case and spacing aside, while the whole item does not, is scored as "
                "that party; a truth party that carries its role, other fields and classes keep the Dojo "
                "score; the raw side keeps the miss; the gate diagnosis does the same",
    ),
    ScoringHotfix(
        id="SHF-034",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.scoring_hotfixes:credit_filler_free_text", "0980b36651fbfbc2c26c696cf9cadb50ed43c7e99fe5516d4406fb147d288450"),
            ("mailroom_sandbox.scoring_hotfixes:_filler_tokens", "1658c2aa2815d9ad455de15ff2f3ce625c40868343e40b8b2a5163bdefc135fd"),
            ("mailroom_sandbox.scoring_hotfixes:_text_facts", "b10e109d142a21d353657e0cfe8f42090b550f78da233cd2762cfcf30ff09081"),
            ("mailroom_sandbox.scoring_hotfixes:_text_triggers", "aafd965d449d2c9c64c5be573a68db97b96ef994d62beac94ef25e3395bc0fcd"),
            ("mailroom_sandbox.scoring_hotfixes:_fold_fact_numbers", "46e7df98bc743e747ed7bf30e75c756c75364c4d9f9395158d29f0dd1ab16b09"),
            ("value:mailroom_sandbox.scoring_hotfixes:FILLER_FREE_TEXT_FIELDS", "8e9045755c4a8f83f594600643bfc2725325390bc3be88c23364a149e3c6ebf7"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FILLER_WORDS", "993bf20fb60056c6971cbcb996174b21013e847d4b30237d0f890a94848716e9"),
            ("value:mailroom_sandbox.scoring_hotfixes:_FORUM_RULES_TAIL", "5c4a7ae464e64417b5275d822df3aac5a92705c6ba0b7d31fe614e3d5fb4bb88"),
            ("value:mailroom_sandbox.scoring_hotfixes:_TERM_DEFAULT_START", "1b6b3a8c88d862487096b6abb746e409355ec00b798fe6776219408f7db3db8b"),
            ("value:mailroom_sandbox.scoring_hotfixes:_OPEN_ENDED_TERM", "09f1d073b980779fa2abffc39397eb46c433e69c88675712b84a6018d74f1ee4"),
            ("value:mailroom_sandbox.scoring_hotfixes:_TERRITORY_APPOSITIVE", "a3a5f1be3265c347790f71a3d72becdd74d5abc344379d72384cfea0ad3b3738"),
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
        ),
        upstream="llm-dojo-scoring (contract free text scored by token overlap, so filler words alone "
                 "lower a correct answer)",
        summary="a contract dispute_forum, territory, renewal_terms, term_length, termination_notice_period "
                "or payment_terms is a match when its word set differs from the truth's only by filler "
                "(articles, auxiliaries, 'agreement', 'basis', a leading 'unless'), they share a word that "
                "is not filler, and both state the same facts and field triggers; a forum is compared "
                "without a trailing procedural-rules clause; a missing territory, route, court or negation "
                "is not filler; a predicted territory's bracketed appositive and a term's default start "
                "(the Effective Date, the date hereof) are dropped, and two open-ended terms with no fact "
                "match; runs after SHF-031; the raw side keeps the token overlap; the gate "
                "diagnosis does the same",
    ),
    ScoringHotfix(
        id="SHF-035",
        layer="sandbox",
        targets=(
            ("mailroom_sandbox.scoring_hotfixes:score_requested_fields", "19a4fb8c8b494f32fee8eb984816bc44721118b1a017f1c6f3fd95dda9f8256e"),
            ("mailroom_sandbox.scoring_hotfixes:requested_fields", "ef40e87e79a0fcddf52eb594d38c650ededba6960b7ebcf004d8cd77fe7f8efa"),
            ("mailroom_sandbox.scoring_hotfixes:not_extraction_field", "5a1c689a19b4d9dadcd742ac6e722b2e74241f98fa0767b34ac1f15e7f76b986"),
            ("mailroom_sandbox.scoring_hotfixes:no_requested_truth", "f8aed9951c2d6a710e344d1545e79a178339778ca93d78b3399e4d957e528692"),
            ("value:mailroom_sandbox.scoring_hotfixes:CORE_CLAUSE_FIELDS", "8770290c5b80e844a06c3c754b9882903dcdbd0e576b57b2061a730e37e322f9"),
            ("value:mailroom_sandbox.scoring_hotfixes:CORE_MARKER", "e0a67fd2b033f833688e6400ac00fc6edb8a04909ae8e307f4e65b9e45b215d9"),
            ("value:mailroom_sandbox.scoring_hotfixes:CORE_LISTS", "a262dda787a0c5bff2e897758faee071f034fe738e0f1a8be924fa2e063bf774"),
            # a misclassified core row (its stored class is not its true class) is scored on the true class's
            # class core from the committed core list
            ("mailroom_sandbox.scoring_hotfixes:wrong_class", "6316c4afc0913a28268a8b3a1bd369ec84e6e13270cf6b2955a10dea2cb0e8fe"),
            ("mailroom_sandbox.scoring_hotfixes:_class_core", "f4de2c36d610e80213196500bed897ae511ef2b1f67cbbecce4f5e962e3eb4f4"),
            ("value:mailroom_sandbox.scoring_hotfixes:FIELDS_CLASS", "665f598e34d8f001276e8f855cac79ba2bed2f1c862d23fd4fc6a0f8dcef1c4b"),
            ("file:config/extraction/core_fields_v1.json#classes", "dfe9221396bf4f1cf69381863f28bbf0e34b8ec77ecba49c499707bf1400fff3"),
            ("file:config/extraction/core_fields_v2.json#classes", "01eb607d5b2667b94e2b9d54e4ab2631890a70eaf4e31188514ccf64f262d9a5"),
            # the per-row request record: written at extraction set-up (HF-064), stored on the result,
            # read by the scorer, the gate's label count and a re-scored earlier extraction
            ("mailroom_sandbox.subclass_extraction:_record_requested", "4ec47656c3ed98593e4faeb8547da5cc18636a38a51e6e36c1de32f26d5a9dc1"),
            ("mailroom_sandbox.eval.runners:_run_pipeline_doc", "8ac451cfa4337b38bf279a02cdeb57871a56c09f72bacfa848e9dc91a81a7dbe"),
            ("mailroom_sandbox.eval.runners:_score_pipeline_extraction", "c64d36b32a8ef3282bc45fdb834579f4c104b777333088a95d6be1c58dee32a1"),
            ("mailroom_sandbox.eval.scoring:score_extraction_row", "cc13abb2f783e1494da7795a63d3c8b1778bc1aa75a9068eb35100841fb202c5"),
            ("mailroom_sandbox.eval.scoring:_score_extraction_row_once", "99ee629b095def9c5beeba8fbe4a22b328f8feb4dbd2933b59416f5e82987f10"),
            ("mailroom_sandbox.job.gate:labelled_count", "f739af4070dba2eb7407a29d6cc100beeb71e5e16869574112c9adbf73e6b5d4"),
            ("mailroom_sandbox.job.gate:unit_scored", "6a2f26efcad47ec9255c01c00b33d8751aa195204bfcfd1180616854a3bdc353"),
            ("mailroom_sandbox.job.gate:requested_scope", "f85e9f9f158b5bfbf6d753c7aef69dd47d858646b66319a1ce39c22fde58a90a"),
            ("mailroom_sandbox.job.gate:_request_record", "6cb87a7fcaba4fbb84039d6caa9e604b106474cd49f127c10c8247ee9e148fd6"),
            # the gate's lowest-field diagnosis and miss type follow the headline's requested fields
            ("mailroom_sandbox.job.gate_causes:_field_scores", "822778a24a34a32a49ee3a1923dd327780539523eded50df857445d3c83caae8"),
            ("mailroom_sandbox.job.gate_causes:extraction_miss", "e5483001edd43c3088fdd042a21c2f0f6577eaa0cd21ef551720eee8acddf4b2"),
            # the offline merger entity check scores a core run's entities on its requested fields
            ("mailroom_sandbox.job.merger_entities:_score_doc", "34d9fbbb8e8b3029725db9935e3b24e8521d419f36f166d2fb8935bf26fe2cd6"),
        ),
        upstream="sandbox (core-only extraction, job.core_fields: a core run asks for the core fields only, "
                 "so a label on any other field is not truth for that read)",
        summary="a core row (its stored result carries core_fields v1 and schema_fields_requested) is scored "
                "only on its requested fields and its class's own clause track (contract cuad_*, merger "
                "maud_*): every other extraction field leaves both sides of the headline, an unrequested "
                "label is named not_requested (not a miss, false positive or hallucination) and a value the "
                "pipeline back-filled unasked is not scored; a row with no requested truth is unscored; a "
                "misclassified core row (its stored schema_fields_class is not its true class) is scored on its "
                "true class's class core and clause track, a zero like a full row, never unscored; the gate "
                "counts only requested labels; a full-schema row, and the raw side, score as before",
    ),
)

_BY_ID = {fix.id: fix for fix in HOTFIXES}
#: The fixes a row extraction score can depend on.
EXTRACTION_FIXES = frozenset({
    "SHF-001", "SHF-002", "SHF-003", "SHF-004", "SHF-010", "SHF-015", "SHF-016", "SHF-017", "SHF-018",
    "SHF-019", "SHF-020", "SHF-021", "SHF-022", "SHF-024", "SHF-025", "SHF-026", "SHF-031", "SHF-032",
    "SHF-033", "SHF-034", "SHF-035",
})
_ACTIVE: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar(
    "sandbox_scoring_hotfixes_active", default=frozenset())
_STATUS: dict[str, str] = {}

#: The run-level and row-level keys whose raw Dojo-pin value is kept beside the hotfixed one.
HEADLINE_KEYS: tuple[str, ...] = (
    "overall_extraction_score", "extraction_precision", "extraction_recall", "extraction_f1",
    "extraction_f2", "entity_list_f1", "tp", "fp", "fn", "maud_accuracy", "cuad_presence_f1",
    "n_hallucinated", "n_documented_absent", "hallucination_rate",
    "match", "exact_match", "accuracy", "f1_macro", "n_scored", "n_no_truth", "abstain",
    "error_count", "extraction_overall", "extraction_f1_micro", "extraction_f1_mean",
    "class_correct", "routing_accuracy",
)


# --- fingerprints and status ------------------------------------------------------------------

def _resolve(target: str) -> Any:
    module, _, qual = target.partition(":")
    obj: Any = importlib.import_module(module)
    for part in qual.split("."):
        obj = getattr(obj, part)
    return obj


def source_sha(obj: Any) -> str:
    """sha256 of the (unwrapped) source of ``obj``: what a fix's fingerprint records."""
    return hashlib.sha256(inspect.getsource(inspect.unwrap(obj)).encode("utf-8")).hexdigest()


def _file_source(target: str) -> str | None:
    """The target's source as written in its module file (decorators included), or None.

    Read from the file, not the live attribute, so a test or caller that patches the target
    (``monkeypatch.setattr``) does not change the fingerprint of the code the fix corrects.
    Same text as ``inspect.getsource`` on the unpatched function.
    """
    import ast

    module, _, qual = target.partition(":")
    path = getattr(importlib.import_module(module), "__file__", None)
    if not path or not str(path).endswith(".py"):
        return None
    text = Path(path).read_text(encoding="utf-8")
    nodes: list[Any] = ast.parse(text).body
    node: Any = None
    for part in qual.split("."):
        node = next((n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and n.name == part), None)
        if node is None:
            return None
        nodes = node.body
    start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
    return "".join(text.splitlines(keepends=True)[start - 1:node.end_lineno])


FILE_TARGET = "file:"
_PACKAGE_PREFIX = "src/mailroom_sandbox/"


def data_path(rel: str) -> Path | None:
    """A repository data file a fix reads (``file:`` targets): the source checkout, else ``SANDBOX_ROOT``.

    The checkout copy is found next to this package (``src/mailroom_sandbox``); the Modal job worker
    bundles the file under its ``SANDBOX_ROOT`` (``deploy/modal_job.py``). A target inside the package
    itself (``src/mailroom_sandbox/...``) is also looked up relative to the imported package, because
    the worker image and a wheel install ship the package with no ``src/`` directory around it.
    """
    from mailroom_sandbox.paths import repo_root

    package = Path(__file__).resolve().parent
    candidates = [package.parents[1] / rel, repo_root() / rel]
    if rel.startswith(_PACKAGE_PREFIX):
        candidates.append(package / rel[len(_PACKAGE_PREFIX):])
    return next((path for path in candidates if path.is_file()), None)


VALUE_TARGET = "value:"


def _canonical(value: Any) -> str:
    """A stable text form of a constant: sets and mappings sorted, a regex as pattern plus flags."""
    if isinstance(value, re.Pattern):
        return f"re({value.pattern!r}, {int(value.flags)})"
    if isinstance(value, (set, frozenset)):
        return "set(" + ",".join(sorted(_canonical(v) for v in value)) + ")"
    if isinstance(value, Mapping):
        return "map(" + ",".join(sorted(f"{_canonical(k)}:{_canonical(v)}" for k, v in value.items())) + ")"
    if isinstance(value, (list, tuple)):
        return type(value).__name__ + "(" + ",".join(_canonical(v) for v in value) + ")"
    if callable(value):  # a dispatch table lists functions: name them, never print an address
        return f"callable({getattr(value, '__module__', '')}:{getattr(value, '__qualname__', repr(value))})"
    return repr(value)


def value_sha(value: Any) -> str:
    """sha256 of :func:`_canonical` ``(value)``: what a ``value:`` target records."""
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def target_sha(target: str) -> str:
    if target.startswith(VALUE_TARGET):
        # The live value, not file text: a constant has no source of its own and may be derived from
        # another module's data (``frozenset(CORRESPONDENCE_TOPICS)``), so its value is what decides.
        return value_sha(_resolve(target[len(VALUE_TARGET):]))
    if target.startswith(FILE_TARGET):
        rel, _, key = target[len(FILE_TARGET):].partition("#")
        path = data_path(rel)
        if path is None:
            raise FileNotFoundError(target)
        if not key:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        # One top-level JSON key, canonically serialised: a rebuild that only moves provenance
        # beside it (a registry hash, key order, indentation) keeps the pin.
        value = json.loads(path.read_text(encoding="utf-8"))[key]
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False).encode("utf-8")).hexdigest()
    source = _file_source(target)
    if source is not None:
        return hashlib.sha256(source.encode("utf-8")).hexdigest()
    return source_sha(_resolve(target))


def module_sha256() -> str:
    """sha256 of this module: the scoring-hotfix code identity a run lock records."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _fix_status(fix: ScoringHotfix) -> str:
    """``stale`` when any readable target changed, else ``unavailable`` when one is unreadable."""
    unavailable = False
    for target, sha in fix.targets:
        try:
            current = target_sha(target)
        except Exception as exc:  # noqa: BLE001 — optional module (pipeline extra)
            _log.debug("%s: %s unavailable: %s", fix.id, target, exc)
            unavailable = True
            continue
        if current != sha:
            _log.warning("%s not applied: %s changed since the fix was validated "
                         "(re-validate it or retire it; docs/scoring-hotfixes.md)", fix.id, target)
            return "stale"
    return "unavailable" if unavailable else "current"


def status(fixes: Sequence[ScoringHotfix] | None = None, *, refresh: bool = False) -> dict[str, str]:
    """``{id: current | stale | unavailable}``; cached per process (``refresh`` recomputes)."""
    fixes = HOTFIXES if fixes is None else fixes
    out: dict[str, str] = {}
    for fix in fixes:
        if not any(fix is f for f in HOTFIXES):  # a caller's candidate never touches the cache
            out[fix.id] = _fix_status(fix)
            continue
        if refresh or fix.id not in _STATUS:
            _STATUS[fix.id] = _fix_status(fix)
        out[fix.id] = _STATUS[fix.id]
    return out


def current_ids() -> frozenset[str]:
    """The fixes whose every target still matches its fingerprint."""
    return frozenset(i for i, s in status().items() if s == "current")


def stale() -> list[str]:
    return sorted(i for i, s in status(refresh=True).items() if s == "stale")


def describe() -> dict[str, Any]:
    """Portable scoring-hotfix identity for run locks: module sha and each fix's fingerprints."""
    return {
        "module_sha256": module_sha256(),
        "fixes": [{"id": f.id, "layer": f.layer,
                   "targets": [{"target": t, "source_sha256": s} for t, s in f.targets]}
                  for f in HOTFIXES],
    }


# --- the on/off switch ------------------------------------------------------------------------

def is_active(fix_id: str) -> bool:
    return fix_id in _ACTIVE.get()


def enabled(fix_id: str) -> bool:
    """A fix that applies outside a scoring call (truth preparation): on whenever it is current."""
    return fix_id in current_ids()


@contextlib.contextmanager
def hotfixed(ids: Sequence[str] | None = None) -> Iterator[frozenset[str]]:
    """Score with the current fixes on (or only ``ids`` among them); yields the ids that are on."""
    install()
    on = current_ids() if ids is None else current_ids() & frozenset(ids)
    token = _ACTIVE.set(on)
    try:
        yield on
    finally:
        _ACTIVE.reset(token)


@contextlib.contextmanager
def raw() -> Iterator[None]:
    """Score as the Dojo pin and the unpatched sandbox code do (every fix off).

    SHF-023 is not a per-row fix: it keeps both sides off the network, so it is installed here too.
    """
    install()
    token = _ACTIVE.set(frozenset())
    try:
        yield None
    finally:
        _ACTIVE.reset(token)


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def changed_keys(raw_payload: Mapping[str, Any], fixed_payload: Mapping[str, Any],
                 keys: Iterable[str]) -> list[str]:
    """The ``keys`` whose hotfixed value differs from the raw Dojo-pin value (NaN equals NaN)."""
    return sorted(k for k in keys if not _same(raw_payload.get(k), fixed_payload.get(k)))


def merge_dual(raw_payload: Mapping[str, Any], fixed_payload: Mapping[str, Any], active: Sequence[str],
               *, keys: Sequence[str] = HEADLINE_KEYS) -> dict[str, Any]:
    """The hotfixed payload with ``raw_dojo``, ``scoring_hotfixes`` and ``scoring_hotfixes_changed``."""
    out = dict(fixed_payload)
    present = [k for k in keys if k in raw_payload or k in fixed_payload]
    out["raw_dojo"] = {k: raw_payload.get(k) for k in present}
    out["scoring_hotfixes"] = sorted(active)
    out["scoring_hotfixes_changed"] = changed_keys(raw_payload, fixed_payload, present)
    return out


def dual(compute: Callable[[], Mapping[str, Any]], *, keys: Sequence[str] = HEADLINE_KEYS) -> dict[str, Any]:
    """Run ``compute`` raw and hotfixed; return the merged dual record."""
    with raw():
        raw_payload = compute()
    with hotfixed() as on:
        fixed_payload = compute()
    return merge_dual(raw_payload, fixed_payload, on, keys=keys)


def headline_basis() -> dict[str, Any]:
    """What a report states about which number is the headline."""
    return {"headline": "hotfixed", "raw_key": "raw_dojo", "fixes_key": "scoring_hotfixes",
            "doc": "docs/scoring-hotfixes.md"}


# --- SHF-002/003/004: field scorers inside the vendored Dojo ---------------------------------

_NAME_IGNORABLE = frozenset({"the", "mr", "mrs", "ms", "dr", "prof", "jr", "sr", "ii", "iii"})


def _name_tokens(text: Any) -> set[str]:
    from llm_dojo_scoring.scoring import field_scoring as fs

    return {t for t in fs._tokenize(fs.normalize_text(text)) if len(t) > 1 and t not in _NAME_IGNORABLE}


def fixed_name_score(original: Callable[..., float], pred: Any, exp: Any, embedding: Any = None) -> float:
    """SHF-002: a strict token subset / superset is a partial match, not 1.0."""
    score = original(pred, exp, embedding=embedding)
    if score < 1.0:
        return score
    tp, te = _name_tokens(pred), _name_tokens(exp)
    if tp and te and tp != te and (tp < te or te < tp):
        return round(len(tp & te) / len(tp | te), 4)
    return score


# One address. The local part is taken as written; the domain is not a name token.
# A dotted domain or a single internal token (Enron@ENRON). The value is a name field, so a
# word@word there is an address rather than prose.
_EMAIL_ADDRESS = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9](?:[A-Za-z0-9._%+-]*[A-Za-z0-9])?)@([A-Za-z0-9.-]{2,})(?![A-Za-z0-9.-])"
)


def _contact_tokens(text: Any) -> set[str] | None:
    """Name tokens of a value that is one email address, or None when it is not.

    A display name beside the address is the same contact only when it adds no token the local
    part does not already have (``John Arnold <John.Arnold@enron.com>``). Extra tokens (a second
    person) leave the value as an ordinary name, so the scorer does not call two people one.
    """
    raw = str(text or "").strip()
    found = list(_EMAIL_ADDRESS.finditer(raw))
    if len(found) != 1:
        return None
    parts = re.split(r"[._+\-]+", found[0].group(1).lower())
    tokens = {part for part in parts if len(part) > 1 and part not in _NAME_IGNORABLE}
    if not tokens:
        return None
    leftover = _name_tokens(_EMAIL_ADDRESS.sub(" ", raw))
    if leftover - tokens:
        return None
    return tokens


def _address_name_tokens(text: Any) -> set[str] | None:
    """Name tokens an address stands for, or None when the value is not one address.

    A bare mailbox uses its local part (``John.Arnold@enron.com``). An Exchange path or a display
    name uses the name before the first slash or the address (``Randy Rice/OTS/Enron@ENRON``),
    and that written name wins over the local part, so a different person in the local part is
    not substituted.
    """
    raw = str(text or "").strip()
    found = list(_EMAIL_ADDRESS.finditer(raw))
    if len(found) != 1:
        return None
    written = _name_tokens(raw[:found[0].start()].split("/")[0])
    if written:
        return written
    return _contact_tokens(raw)


def fixed_contact_score(original: Callable[..., float], pred: Any, exp: Any, embedding: Any = None) -> float:
    """SHF-017: an address and a name with the same tokens are the same contact.

    Applied only when the name scorer has not already called them equal, and only when the tokens
    are the same set. ``John`` against ``John Arnold`` stays the partial match, and a different
    person stays a miss.
    """
    score = original(pred, exp, embedding=embedding)
    if score >= 1.0:
        return score
    left, right = _address_name_tokens(pred), _address_name_tokens(exp)
    if left and right and left == right:
        return 1.0
    if left and left == _name_tokens(exp):
        return 1.0
    if right and right == _name_tokens(pred):
        return 1.0
    return score


_ISO = r"USD|EUR|GBP|JPY|CAD|AUD|NZD|CHF|CNY|INR|HKD|SGD|MXN|BRL"


# Currency names a money string can state in words. A bare "pound(s)" is left out (a weight), and a
# bare "dollar(s)" means USD only when nothing else is stated, as a bare "$" does. A qualified dollar
# names its own currency: Canadian, Australian, Hong Kong, New Zealand and Singapore dollars, before
# or after the word ("1,000 dollars Canadian") and by abbreviation ("HK dollars").
_CURRENCY_WORDS = (
    (r"EUROS?", "EUR"), (r"(?:POUNDS?\s+)?STERLING|BRITISH\s+POUNDS?", "GBP"), (r"YEN", "JPY"),
    (r"U\.?S\.?\s+DOLLARS?", "USD"),
    (r"(?:CANADIAN|CA)\s+DOLLARS?|DOLLARS?\s+CANADIAN", "CAD"),
    (r"(?:AUSTRALIAN|AU)\s+DOLLARS?|DOLLARS?\s+AUSTRALIAN", "AUD"),
    (r"(?:HONG\s+KONG|HK)\s+DOLLARS?|DOLLARS?\s+HONG\s+KONG", "HKD"),
    (r"(?:NEW\s+ZEALAND|NZ)\s+DOLLARS?|DOLLARS?\s+NEW\s+ZEALAND", "NZD"),
    (r"(?:SINGAPORE|SG)\s+DOLLARS?|DOLLARS?\s+SINGAPORE", "SGD"),
)


# Adjectives that qualify a dollar sign when they stand right before it ("Canadian $5,000").
_DOLLAR_ADJECTIVES = (
    (r"U\.?S\.?", "USD"), (r"CANADIAN", "CAD"), (r"AUSTRALIAN", "AUD"), (r"HONG\s+KONG", "HKD"),
    (r"NEW\s+ZEALAND", "NZD"), (r"SINGAPORE", "SGD"),
)


def currencies(text: Any) -> set[str]:
    """Explicit currencies a money string states (ISO code, symbol or name); empty when none.

    A ``$`` takes the currency of a prefix attached to it (``C$``, ``HK$``) or of an adjective right
    before it (``US $``, ``Canadian $``, ``Hong Kong $``). Any other ``$``, and a bare "dollars",
    reads as USD only when the string states no other currency: beside one it adds nothing
    (``CAD $1,000`` and ``$1,000 CAD`` are CAD, ``$1,000 (approx. EUR 900)`` is EUR).
    """
    t = str(text or "").upper()
    found = set(re.findall(rf"(?<![A-Z])({_ISO})(?![A-Z])", t))
    for symbol, code in (("€", "EUR"), ("£", "GBP"), ("¥", "JPY")):
        if symbol in t:
            found.add(code)
    for word, code in _CURRENCY_WORDS:
        if re.search(rf"(?<![A-Z])(?:{word})(?![A-Z])", t):
            found.add(code)
    for prefix, code in (("US", "USD"), ("C", "CAD"), ("CA", "CAD"), ("A", "AUD"), ("AU", "AUD"),
                         ("HK", "HKD"), ("NZ", "NZD"), ("S", "SGD")):
        if re.search(rf"(?<![A-Z]){prefix}\$", t):
            found.add(code)
    # A currency adjective right before the sign names the dollar, with up to two spaces between:
    # "US $5,000", "Canadian $5,000". Only the whole word, never a single letter or a state code
    # ("Plan A $5,000", "San Jose, CA $5,000" stay a plain dollar).
    for adjective, code in _DOLLAR_ADJECTIVES:
        if re.search(rf"(?<![A-Z])(?:{adjective})\s{{0,2}}\$", t):
            found.add(code)
    # A bare "$" or "dollars" means USD only when the string states no other currency ("CAD $1,000" is CAD).
    if not found and re.search(r"(?<![A-Z])\$|(?<![A-Z])DOLLARS?(?![A-Z])", t):
        found.add("USD")
    return found


def fixed_money_score(original: Callable[..., float], pred: Any, exp: Any, embedding: Any = None) -> float:
    """SHF-003: equal amounts in different stated currencies do not match."""
    score = original(pred, exp, embedding=embedding)
    if score >= 1.0:
        cp, ce = currencies(pred), currencies(exp)
        if cp and ce and cp.isdisjoint(ce):
            return 0.0
    return score


def _compact_id(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def fixed_id_score(original: Callable[..., float], pred: Any, exp: Any, embedding: Any = None) -> float:
    """SHF-004: identifiers equal after dropping punctuation and spacing match."""
    score = original(pred, exp, embedding=embedding)
    if score < 1.0 and _compact_id(pred) and _compact_id(pred) == _compact_id(exp):
        return 1.0
    return score


_FIELD_FIXES = (("score_name_field", "SHF-002", fixed_name_score),
                ("score_name_field", "SHF-017", fixed_contact_score),
                ("score_money_field", "SHF-003", fixed_money_score),
                ("score_id_field", "SHF-004", fixed_id_score))


def install() -> None:
    """Install the switchable Dojo field-scorer wrappers (idempotent; off unless active)."""
    try:
        from llm_dojo_scoring.scoring import field_scoring as fs
    except Exception as exc:  # noqa: BLE001
        _log.debug("field scorers unavailable: %s", exc)
        return
    with _INSTALL_LOCK:  # the scorer and its FIELD_SCORERS entries are swapped as one step
        _install_field_fixes(fs)
        _install_offline_embeddings(fs)


_INSTALL_LOCK = threading.Lock()


def _no_remote_embeddings(self: Any) -> None:
    """SHF-023: the matcher's remote embedding client is never built (``_load_remote`` replaced)."""
    self._client = None


setattr(_no_remote_embeddings, _MARK, "SHF-023")


def _cached_local_embeddings(self: Any) -> None:
    """SHF-023: the local sentence-transformers model loads from cached weights only (``_load_local`` replaced).

    The vendored loader downloads the model from Hugging Face when it is installed but not cached.
    """
    if self._model_loaded:
        return
    self._model_loaded = True
    try:
        from sentence_transformers import SentenceTransformer

        from llm_dojo_scoring.scoring.field_scoring import get_embedding_model

        self._model = SentenceTransformer(get_embedding_model(), local_files_only=True)
    except Exception:  # noqa: BLE001 — as the vendored loader: no model, string-only scores
        self._model = None


setattr(_cached_local_embeddings, _MARK, "SHF-023")


def _install_offline_embeddings(fs: Any) -> None:
    """SHF-023: keep the Dojo's embedding second signal off the network, on both scoring sides.

    The vendored ``_EmbeddingMatcher`` uses the local sentence-transformers model when it loads and
    otherwise calls OpenRouter's ``openai/text-embedding-3-small`` whenever ``OPENROUTER_API_KEY``
    is set. The sandbox does not install sentence-transformers, so a live run (key set) scored
    names and free text with remote embeddings while an offline rescore or gate (no key) scored the
    same rows lexically, and the embedding calls bypassed the run's spend cap and served-model
    audit. With the remote client gone, and the local model read from cached weights only (the
    vendored loader would download it), the signal is a cached local model or nothing, everywhere.
    """
    matcher = getattr(fs, "_EmbeddingMatcher", None)
    if matcher is None or "SHF-023" not in current_ids():
        return
    if getattr(matcher.__dict__.get("_load_remote"), _MARK, None) != "SHF-023":
        matcher._load_remote = _no_remote_embeddings
    if getattr(matcher.__dict__.get("_load_local"), _MARK, None) != "SHF-023":
        matcher._load_local = _cached_local_embeddings
    instance = getattr(matcher, "_instance", None)
    if instance is not None and getattr(instance, "_client", None) is not None:
        instance._client = None
        if getattr(instance, "_model", None) is None:
            instance._vectors.clear()  # vectors the remote client embedded before the guard


def _chain_has(fn: Any, fix_id: str) -> bool:
    """True when ``fix_id`` already wraps ``fn`` (install is called on every score)."""
    seen: set[int] = set()
    current = fn
    while current is not None and id(current) not in seen:
        if getattr(current, _MARK, None) == fix_id:
            return True
        seen.add(id(current))
        current = getattr(current, "__wrapped__", None)
    return False


def _install_field_fixes(fs: Any) -> None:
    for name, fix_id, fixed in _FIELD_FIXES:
        original = getattr(fs, name)
        if _chain_has(original, fix_id):
            continue

        def make(orig: Callable[..., float], fid: str, fn: Callable[..., float]) -> Callable[..., float]:
            @functools.wraps(orig)
            def wrapper(pred: Any, exp: Any, embedding: Any = None) -> float:
                if is_active(fid):
                    return fn(orig, pred, exp, embedding)
                return orig(pred, exp, embedding=embedding)

            setattr(wrapper, _MARK, fid)
            return wrapper

        wrapper = make(original, fix_id, fixed)
        setattr(fs, name, wrapper)
        for key, value in list(fs.FIELD_SCORERS.items()):
            if value is original:
                fs.FIELD_SCORERS[key] = wrapper


# --- SHF-018: subclass schema and claim-absent insurance fields -------------------------------

#: Insurance list fields a labeling template can fill without the item appearing in the claim.
_CLAIM_LIST_FIELDS = frozenset({"supporting_documents", "keywords"})
_SCHEMA_FALLBACK = frozenset({"", "unknown", "other"})


def subclass_dropped_fields(doc_type: str, subclass: str | None) -> frozenset[str]:
    """Fields the committed subclass extraction schema does not request.

    A missing subclass, ``unknown``, ``other``, or a subclass with no list (the insurance FNOL
    lines that keep the class schema) drops nothing.
    """
    sub = _schema_subclass(doc_type, subclass)
    if sub in _SCHEMA_FALLBACK:
        return frozenset()
    from mailroom_sandbox.subclass_fields import load_field_lists

    entry = ((load_field_lists().get("classes") or {}).get(str(doc_type or "")) or {}).get(sub)
    if not isinstance(entry, Mapping):
        return frozenset()
    return frozenset(str(name) for name in (entry.get("drop") or ()))


def _schema_subclass(doc_type: str, subclass: str | None) -> str:
    """The canonical subclass token the field lists are keyed by.

    Contract truth carries the Hub's CUAD folder spelling (``License_Agreements``, ``Consulting
    Agreements``) and so do its reviewed SHF-013 corrections, while the field lists and the
    corporate registry are keyed by token (``license``, ``consulting``): an unnormalized lookup
    found no list and silently kept the class schema.
    """
    from mailroom_sandbox.experiment_splits import _subclass_token

    raw = str(subclass or "").strip()
    return _subclass_token(str(doc_type or ""), raw) if raw else ""


# --- SHF-026: truth on a field outside the subclass schema ------------------------------------

OUTSIDE_SUBCLASS_SCHEMA = "outside_subclass_schema"


def _subclass_extension_fields(doc_type: str) -> dict[str, frozenset[str]]:
    """``{subclass token: the fields that subclass adds to its class}`` for one class.

    The committed field lists' ``add`` entries, and for corporate records the Dojo registry's
    extension entities (``corporate_record_schema.SUBCLASS_SCHEMAS``), which the dedicated
    corporate composer (HF-020/HF-021) sends instead of the field lists.
    """
    from mailroom_sandbox.subclass_fields import load_field_lists

    cls = str(doc_type or "")
    lists = (load_field_lists().get("classes") or {}).get(cls) or {}
    out = {str(sub): frozenset(str(n) for n in (entry.get("add") or {}))
           for sub, entry in lists.items() if isinstance(entry, Mapping)}
    if cls == "corporate_record":
        from llm_dojo_scoring.schemas.corporate_record_schema import SUBCLASS_SCHEMAS

        for sub, schema in SUBCLASS_SCHEMAS.items():
            out[str(sub)] = out.get(str(sub), frozenset()) | {str(e.key) for e in schema.entities}
    return out


def subclass_off_schema_fields(doc_type: str, subclass: str | None) -> frozenset[str]:
    """Fields another subclass of the class adds that this subclass's schema does not offer.

    A ``bylaws`` record is never asked for a ``board_resolution``'s ``acting_body``, so a label on
    it (two heldout documents a reviewed SHF-013 correction moved from ``board_resolution`` to
    ``bylaws``) is not truth for that document. A missing subclass, ``unknown``, ``other`` or a
    subclass with no schema keeps every field, as SHF-018 keeps the class schema; a class field
    (corporate ``CORE_FIELDS``) is never outside, and neither is a sandbox schema extension of the
    class (``schema_extensions``: merger ``agreement_date``), which belongs to every subclass of it
    (SHF-025 decides from the request record whether it is scored).
    """
    sub = _schema_subclass(doc_type, subclass)
    if sub in _SCHEMA_FALLBACK:
        return frozenset()
    extensions = _subclass_extension_fields(doc_type)
    if sub not in extensions:
        return frozenset()
    outside = set().union(*extensions.values()) - extensions[sub] - set(_schema_extensions.field_types(doc_type))
    if str(doc_type or "") == "corporate_record":
        from llm_dojo_scoring.schemas.corporate_record_schema import CORE_FIELDS

        outside -= set(CORE_FIELDS)
    return frozenset(outside)


def drop_off_schema_truth(doc_type: str, subclass: str | None, expected: Mapping[str, Any] | None,
                          predicted: Mapping[str, Any] | None
                          ) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-026: ``(expected, predicted, notes)`` without the fields outside the subclass schema.

    Unlike a field SHF-018 drops (scored when both sides agree), a field another subclass adds was
    never part of this document's request, so its label is a record of another reading, not truth:
    it leaves both sides, whatever they say, and is named ``outside_subclass_schema``. That is what
    the staged cut already does (it carries no such label), so the direct overlay path now agrees.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    for field in sorted(subclass_off_schema_fields(doc_type, subclass)):
        if field in scoped_expected or field in scoped_predicted:
            scoped_expected.pop(field, None)
            scoped_predicted.pop(field, None)
            notes[field] = OUTSIDE_SUBCLASS_SCHEMA
    return scoped_expected, scoped_predicted, notes


def _list_items(value: Any) -> list[Any] | None:
    """A non-empty list value, or None when the field is not a populated list."""
    from llm_dojo_scoring.schemas.gt_metadata import is_empty_value, parse_json_container

    parsed = parse_json_container(value)
    if not isinstance(parsed, (list, tuple)):
        return None
    items = [item for item in parsed if not is_empty_value(item)]
    return items or None


def _norm_item(item: Any) -> str:
    return " ".join(str(item).casefold().split())


def _blank(value: Any) -> bool:
    from llm_dojo_scoring.schemas.gt_metadata import is_empty_value, parse_json_container

    parsed = parse_json_container(value)
    if isinstance(parsed, (list, tuple)):
        return not [item for item in parsed if not is_empty_value(item)]
    return bool(is_empty_value(parsed))


def _contacts_equal(left: Any, right: Any) -> bool:
    """SHF-017's token rule, so a dropped name field keeps an equivalent address."""
    a, b = _address_name_tokens(left), _address_name_tokens(right)
    if a and b and a == b:
        return True
    if a and a == _name_tokens(right):
        return True
    return bool(b) and b == _name_tokens(left)


def _lists_equivalent(left: list[Any], right: list[Any]) -> bool:
    if len(left) != len(right):
        return False
    pool = list(right)
    for item in left:
        for index, other in enumerate(pool):
            if _norm_item(item) == _norm_item(other) or _contacts_equal(item, other):
                del pool[index]
                break
        else:
            return False
    return True


def _same_value(expected: Any, predicted: Any) -> bool:
    """True when the prediction states the same value the truth does, including an equivalent contact."""
    left, right = _list_items(expected), _list_items(predicted)
    if left is not None or right is not None:
        return _lists_equivalent(left or [], right or [])
    if _blank(expected):
        return False
    return _norm_item(expected) == _norm_item(predicted) or _contacts_equal(expected, predicted)


def _in_claim(item: Any, text: str) -> bool:
    """The item occurs as its own words. ``form`` does not match inside ``information``."""
    needle = _norm_item(item)
    if not needle:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", text) is not None


def _prediction_states(item: Any, predicted: Any) -> bool:
    """The prediction lists this item. A longer phrase that merely contains the words does not."""
    return any(_norm_item(other) == _norm_item(item) for other in (_list_items(predicted) or ()))


def apply_subclass_score_scope(
    doc_type: str,
    subclass: str | None,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
    doc_text: str | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-018: ``(expected, predicted, notes)`` scored on the subclass schema.

    A field the subclass schema drops is a miss or a false positive only when the two sides
    disagree: both sides empty, or the same stated value, stays (a correct answer keeps its
    credit). On an insurance claim, a ``supporting_documents`` or ``keywords`` item that is
    neither in the document nor stated by the prediction is not present on that claim, so it
    leaves the gold list. A field with nothing left is omitted. An item the prediction states
    stays, so a correct list is not stripped for wording the document does not repeat
    verbatim. Notes name every field this changed. Without document text the gold list is kept.
    With SHF-026 on, a field outside the subclass schema (another subclass's extension) leaves both
    sides first (:func:`drop_off_schema_truth`).
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    if is_active("SHF-026"):
        scoped_expected, scoped_predicted, notes = drop_off_schema_truth(
            doc_type, subclass, scoped_expected, scoped_predicted)
    for field in sorted(subclass_dropped_fields(doc_type, subclass)):
        if field not in scoped_expected and field not in scoped_predicted:
            continue
        exp_value = scoped_expected.get(field)
        pred_value = scoped_predicted.get(field)
        if (_blank(exp_value) and _blank(pred_value)) or _same_value(exp_value, pred_value):
            continue
        notes[field] = "not_in_subclass_schema"
        scoped_expected.pop(field, None)
        scoped_predicted.pop(field, None)
    if str(doc_type or "") == "insurance_claim" and doc_text:
        text = " ".join(str(doc_text).casefold().split())
        for field in sorted(_CLAIM_LIST_FIELDS):
            if field not in scoped_expected:
                continue
            items = _list_items(scoped_expected[field])
            if items is None:
                continue
            present = [item for item in items
                       if _in_claim(item, text) or _prediction_states(item, scoped_predicted.get(field))]
            if len(present) == len(items):
                continue
            if not present:
                notes[field] = "not_present_on_claim"
                scoped_expected.pop(field, None)
                scoped_predicted.pop(field, None)
            else:
                scoped_expected[field] = present
                notes[field] = "items_not_in_claim"
    return scoped_expected, scoped_predicted, notes


def _distinct_items(value: Any, prefer: Any = None) -> tuple[list[Any] | None, bool]:
    """The first copy of each folded list item, and whether the list changed.

    ``None`` when ``value`` is not a populated list. Folding is case and whitespace only,
    so "New York" and "New York, USA" stay different. A ``prefer`` list supplies the spelling
    to keep when it folds to the same key, so a later exact copy is not dropped for a variant.
    """
    items = _list_items(value)
    if items is None:
        return None, False
    preferred: dict[str, Any] = {}
    for item in _list_items(prefer) or []:
        key = _norm_item(item)
        if key and key not in preferred:
            preferred[key] = item
    seen: set[str] = set()
    kept: list[Any] = []
    changed = False
    for item in items:
        key = _norm_item(item)
        if not key:
            continue
        if key in seen:
            changed = True
            continue
        seen.add(key)
        chosen = preferred.get(key, item)
        if chosen != item:
            changed = True
        kept.append(chosen)
    return kept, changed


def fold_distinct_jurisdictions(
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """SHF-022: ``subsidiary_jurisdictions`` is the set of distinct jurisdictions.

    The corporate subclass schema says so. A specialist that repeats one jurisdiction
    per subsidiary was scored as a false positive for every extra copy. The expected side
    keeps its first spelling. The predicted side keeps that spelling when it has the same
    folded jurisdiction, so a case or spacing variant listed first does not replace the
    gold copy. A non-list value is left alone.
    """
    field = "subsidiary_jurisdictions"
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    changed = False
    if field in scoped_expected:
        kept, did = _distinct_items(scoped_expected[field])
        if did and kept is not None:
            scoped_expected[field] = kept
            changed = True
    if field in scoped_predicted:
        kept, did = _distinct_items(scoped_predicted[field], prefer=scoped_expected.get(field))
        if did and kept is not None:
            scoped_predicted[field] = kept
            changed = True
    return scoped_expected, scoped_predicted, changed


#: Contract fields whose only truth is the CUAD clause span (Dojo ``derived``: ``Expiration Date``
#: for the term, ``Renewal Term`` for the renewal), not a value of the field's own form.
CUAD_SPAN_DURATION_FIELDS: tuple[str, ...] = ("term_length", "renewal_terms")
_NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
    "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60",
    "seventy": "70", "eighty": "80", "ninety": "90", "a": "1", "an": "1",
}
#: Words that open a renewal provision; the renewal's duration is the first one stated after them.
_RENEWAL_CUES = ("renew", "renews", "renewed", "renewal", "renewals", "successive", "extend",
                 "extends", "extended", "extension", "extensions")
_PAREN_NUMERAL = re.compile(r"\(\s*\d+\s*\)")
_DURATION_UNIT = {"day": "day", "days": "day", "week": "week", "weeks": "week", "month": "month",
                  "months": "month", "year": "year", "years": "year"}


def _span_tokens(text: Any) -> list[str]:
    """Lower-case word tokens with "(3)" numerals dropped, number words as digits and units singular.

    ``a`` / ``an`` become ``1`` only right before a unit ("a year"), so "a period" keeps its article.
    """
    raw = _PAREN_NUMERAL.sub(" ", str(text or "").lower()).replace("-", " ")
    words = [_DURATION_UNIT.get(w, w) for w in re.findall(r"[a-z]+|\d+", raw)]
    units = set(_DURATION_UNIT.values())
    return [("1" if i + 1 < len(words) and words[i + 1] in units else w) if w in ("a", "an")
            else _NUMBER_WORDS.get(w, w) for i, w in enumerate(words)]


def _first_duration(tokens: Sequence[str]) -> tuple[str, str] | None:
    """The first ``<number> <unit>`` the tokens state (``a``/``an`` count as one), or None."""
    for i in range(len(tokens) - 1):
        if tokens[i + 1] in ("day", "week", "month", "year"):
            number = _NUMBER_WORDS.get(tokens[i], tokens[i])
            if number.isdigit():
                return number, tokens[i + 1]
    return None


def _renewal_duration(tokens: Sequence[str]) -> tuple[str, str] | None:
    """The first duration stated after the first renewal cue, else the first duration, else None."""
    cue = next((i for i, w in enumerate(tokens) if w in _RENEWAL_CUES), None)
    return _first_duration(tokens[cue:]) if cue is not None else _first_duration(tokens)


def _contains(haystack: Sequence[str], needle: Sequence[str]) -> bool:
    n = len(needle)
    return any(list(haystack[i:i + n]) == list(needle) for i in range(len(haystack) - n + 1))


def credit_cuad_span_durations(
    doc_type: str | None,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-024: a contract term or renewal the CUAD clause span states is a match.

    Their truth is the whole CUAD clause (``Unless terminated sooner, the term of this Agreement
    shall ... continue for a period of five (5) years ...``), while the specialist is asked for the
    duration (``five (5) years``), so the free-text scorer's token overlap gave a correct answer
    about 0.15. A prediction whose words (number words and digits folded, ``(5)`` numerals dropped,
    units singular) occur in that order inside the span is credited by giving the predicted side
    the span. ``term_length`` also needs its first stated duration to be the span's first, so a
    renewal period quoted from the same clause is not credited as the term, and ``renewal_terms``
    needs the duration the span states after its renewal cue (``renewed``, ``successive``, ...), so
    the initial term quoted from the same clause is not credited as the renewal. A prediction that
    states no duration, has under two words, is longer than the span, or that the span does not
    contain keeps the Dojo score. The raw side keeps the token overlap.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    if str(doc_type or "").strip() != "contract":
        return scoped_expected, scoped_predicted, notes
    for field in CUAD_SPAN_DURATION_FIELDS:
        exp, pred = scoped_expected.get(field), scoped_predicted.get(field)
        if not isinstance(exp, str) or not isinstance(pred, str) or exp.strip() == pred.strip():
            continue
        span, said = _span_tokens(exp), _span_tokens(pred)
        if len(said) < 2 or len(said) >= len(span) or not _contains(span, said):
            continue
        stated = _first_duration(said)
        wanted = _first_duration(span) if field == "term_length" else _renewal_duration(span)
        if stated is None or stated != wanted:
            continue
        scoped_predicted[field] = exp
        notes[field] = "cuad_span_contains"
    return scoped_expected, scoped_predicted, notes


# --- SHF-031: a free-text field that states its truth's facts is a match ----------------------
#: Free-text fields whose truth is a clause or sentence, scored by token overlap, where a reader
#: checks the facts the clause states (a period, a date, an amount), not its wording.
FREE_TEXT_FACT_FIELDS: dict[str, tuple[str, ...]] = {
    "contract": ("payment_terms", "termination_notice_period", "term_length", "renewal_terms"),
    "insurance_claim": ("damages_description", "subject_matter"),
}
_FACT_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "thousand": 1000,
}
_FACT_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9,
    "oct": 10, "nov": 11, "dec": 12,
}
#: A duration's unit; a business, calendar or working qualifier is part of the fact.
_FACT_UNITS = ("day", "week", "month", "quarter", "year")
_FACT_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9}
_FACT_WORD = "|".join(sorted(_FACT_NUMBERS, key=len, reverse=True))
#: A number phrase; ``and`` joins words only after hundred or thousand (``one hundred and five`` is 105,
#: ``thirty and sixty`` stays two numbers).
_FACT_PHRASE = re.compile(rf"\b(?:{_FACT_WORD})(?:(?:\s+|-)(?:{_FACT_WORD})"
                          rf"|(?:(?<=hundred)|(?<=thousand))\s+and\s+(?:{_FACT_WORD}))*\b")
_FACT_WORDS_THEN_NUMERAL = re.compile(rf"(?:{_FACT_PHRASE.pattern})\s*\(\s*(\d+)\s*\)")
_FACT_PAREN_NUMERAL = re.compile(r"(\d+)\s*\(\s*\d+\s*\)")
_FACT_MONTH = "|".join(sorted(_FACT_MONTHS, key=len, reverse=True))
_FACT_DATES = (
    (re.compile(rf"\b({_FACT_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b"), ("m", "d", "y")),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_FACT_MONTH})\.?,?\s+(\d{{4}})\b"), ("d", "m", "y")),
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), ("y", "m", "d")),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), ("m", "d", "y")),
)
_FACT_DURATION = re.compile(
    rf"\b(\d+(?:\.\d+)?)[\s-]*(?:(business|calendar|working)[\s-]+)?({'|'.join(_FACT_UNITS)})s?\b")
_FACT_PERCENT = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:%|percent\b|per\s+cent\b)")
_FACT_MONEY = re.compile(r"(?:\$|\busd\s*|\bus\$\s*)(\d+(?:\.\d+)?)(?:\s*(thousand|million|billion)\b)?"
                         r"|\b(\d+(?:\.\d+)?)\s*(thousand|million|billion)?\s*(?:dollars|usd)\b")
_FACT_IDENTIFIER = re.compile(r"\b[a-z0-9]+(?:-[a-z0-9]+)*\b")
_FACT_NOT_IDENTIFIER = re.compile(rf"(?:\d+|st|nd|rd|th|(?:{'|'.join(_FACT_UNITS)})s?)")
_FACT_IMMEDIATE = re.compile(r"\bimmediate(?:ly)?\b")
_FACT_FRACTION = re.compile(r"(?<![\d/])(\d{1,2})\s*/\s*(\d{1,2})(?![\d/])")
#: The event a period runs from or the condition it applies to. A truth's triggers must all be stated
#: (in any of the listed wordings): "45 days after quarter end" is not "45 days after invoice".
_FACT_TRIGGERS: dict[str, re.Pattern[str]] = {
    "invoice": re.compile(r"\binvoic|\bbill(?:ing|ed)?\b|\breceipt\b|\bnet\s+\d"),  # "net 30" runs from the invoice
    "quarter": re.compile(r"\bquarter(?:ly)?\b"),
    "annual": re.compile(r"\bannual(?:ly)?\b|\bend of (?:each|the) (?:calendar |fiscal )?year\b"),
    "monthly": re.compile(r"\bmonthly\b|\bend of (?:each|the) (?:calendar )?month\b"),
    "effective": re.compile(r"\beffective date\b|\bexecution\b|\bsigning\b"),
    "milestone": re.compile(r"\bmilestone"),
    "royalty": re.compile(r"\broyalt"),
    "delivery": re.compile(r"\bdeliver|\bshipment|\bshipped\b"),
    "breach": re.compile(r"\bbreach|\bdefault\b"),
    "convenience": re.compile(r"\bconvenience\b|\bwithout cause\b|\bfor any reason\b|\bat any time\b"),
    "insolvency": re.compile(r"\bbankrupt|\binsolven|\breceivership\b|\bliquidat"),
    "renewal": re.compile(r"\brenew|\bexpir"),
    "automatic": re.compile(r"\bautomatic"),
    "mutual": re.compile(r"\bmutual|\bboth parties\b|\bparties (?:may |shall |so )?agree"),
    "option": re.compile(r"\boption"),
}

#: The triggers each field's truth binds. A term length's "commences on the Effective Date" and a
#: payment clause's "or as mutually agreed" are boilerplate, and insurance prose has none.
_FACT_FIELD_TRIGGERS: dict[str, tuple[str, ...]] = {
    "payment_terms": ("invoice", "quarter", "annual", "monthly", "effective", "milestone", "royalty", "delivery"),
    "termination_notice_period": ("breach", "convenience", "insolvency", "renewal"),
    "renewal_terms": ("automatic", "mutual", "option"),
}


def _text_triggers(text: Any, field: str) -> frozenset[str]:
    """The triggers (``_FACT_TRIGGERS``) of ``field`` that a text names."""
    folded = _fold_fact_numbers(text)
    return frozenset(name for name in _FACT_FIELD_TRIGGERS.get(field, ())
                     if _FACT_TRIGGERS[name].search(folded))


def _number_phrase_value(phrase: str) -> int:
    """``forty-five`` is 45 and ``one hundred twenty`` and ``one hundred and twenty`` are 120."""
    total = current = 0
    for word in re.split(r"[\s-]+", phrase):
        if word == "and":
            continue
        value = _FACT_NUMBERS[word]
        if value == 1000:
            total, current = total + max(current, 1) * 1000, 0
        elif value == 100:
            current = max(current, 1) * 100
        else:
            current += value
    return total + current


def _fold_fact_numbers(text: Any) -> str:
    """Lower-case text with ``thirty (30)`` and ``30 (thirty)`` as ``30`` and number words as digits."""
    folded = _FACT_WORDS_THEN_NUMERAL.sub(r"\1", str(text or "").lower())
    folded = _FACT_PHRASE.sub(lambda m: str(_number_phrase_value(m.group(0))), folded)
    return _FACT_PAREN_NUMERAL.sub(r"\1", folded)


def _text_facts(text: Any) -> frozenset[tuple[Any, ...]]:
    """The checkable facts a text states: dates, durations, percentages, dollar amounts, identifiers
    (five or more characters with a letter and a digit, hyphens ignored) and an immediate trigger."""
    folded = _fold_fact_numbers(text)
    plain = re.sub(r"(?<=\d),(?=\d{3}\b)", "", folded)
    facts: set[tuple[Any, ...]] = set()
    for pattern, order in _FACT_DATES:
        for match in pattern.findall(folded):
            part = dict(zip(order, match))
            month = _FACT_MONTHS.get(part["m"]) or int(part["m"])
            facts.add(("date", int(part["y"]), month, int(part["d"])))
    for number, qualifier, unit in _FACT_DURATION.findall(plain):
        facts.add(("duration", float(number), qualifier, unit))
    for number in _FACT_PERCENT.findall(plain):
        facts.add(("percent", float(number)))
    for lead, lead_scale, trail, trail_scale in _FACT_MONEY.findall(plain):
        number, scale = (lead, lead_scale) if lead else (trail, trail_scale)
        facts.add(("usd", float(number) * _FACT_SCALE.get(scale, 1.0)))
    for token in _FACT_IDENTIFIER.findall(plain):
        compact = token.replace("-", "")
        letters = re.findall(r"[a-z]+", compact)
        if (len(compact) >= 5 and letters and re.search(r"\d", compact)
                and not all(_FACT_NOT_IDENTIFIER.fullmatch(run) for run in letters)):
            facts.add(("id", compact))
    if _FACT_IMMEDIATE.search(folded):
        facts.add(("immediate",))
    for numerator, denominator in _FACT_FRACTION.findall(plain):
        if int(denominator):
            facts.add(("fraction", round(int(numerator) / int(denominator), 4)))
    return frozenset(facts)


#: Free-text fields whose truth, when it states no other fact, is checked on its references and
#: redaction markers (an amount "set out in Exhibit A", a period "within [***] days").
REFERENCE_FACT_FIELDS: dict[str, tuple[str, ...]] = {"contract": ("payment_terms",)}
#: A cited exhibit, schedule, annex, appendix, attachment or section, by its number or capital letter.
_FACT_REFERENCE = re.compile(r"(?i:\b(exhibit|schedule|annex|appendix|attachment|section))\s+"
                             r"(\d+(?:\.\d+)*(?:\([a-z0-9]+\))?|[A-Z]{1,2}(?:-\d+)?)(?![\w.])")
#: A redacted amount or period: ``[***]``, ``[ ]``, ``***``, or the word.
_FACT_REDACTION = re.compile(r"\[\s*(?:\*+|_+|x+|redacted)?\s*\]|\*{3,}|\bredact", re.I)


def _reference_facts(text: Any) -> frozenset[tuple[Any, ...]]:
    """The references (``("ref", "exhibit", "a")``) and redaction marker a text states."""
    raw = str(text or "")
    facts: set[tuple[Any, ...]] = {("ref", kind.lower(), ident.lower()) for kind, ident in _FACT_REFERENCE.findall(raw)}
    if _FACT_REDACTION.search(raw):
        facts.add(("redacted",))
    return frozenset(facts)


def credit_free_text_facts(
    doc_type: str | None,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-031: a free-text field that states every fact its truth states is a match.

    The truth of these fields is a clause (``Licensee shall pay each invoice within thirty (30)
    days of receipt``) scored by token overlap, so a prediction that states its one checkable fact
    (``Net 30 days``) scored about 0.3. A prediction is credited (the predicted side takes the
    truth, as SHF-024 does) when the truth states at least one fact (``_text_facts``: a date, a
    duration, a percentage, a dollar amount, a fraction, an identifier, an immediate trigger), the
    prediction states all of them and every trigger the truth names (``_text_triggers``: the
    invoice, quarter or effective date a period runs from, a breach or convenience condition, an
    automatic or mutual renewal), and it states no more than three times as many facts as the
    truth, so a prediction listing every number in the clause is not. Truth without facts, an empty prediction,
    other classes and other fields keep the Dojo score. The raw side keeps the token overlap.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    for field in FREE_TEXT_FACT_FIELDS.get(str(doc_type or "").strip(), ()):
        exp, pred = scoped_expected.get(field), scoped_predicted.get(field)
        if not isinstance(exp, str) or not isinstance(pred, str) or not pred.strip():
            continue
        if exp.strip() == pred.strip():
            continue
        truth, said = _text_facts(exp), _text_facts(pred)
        if not truth and field in REFERENCE_FACT_FIELDS.get(str(doc_type or "").strip(), ()):
            # payment terms whose truth states no number: its exhibit/section references and
            # redaction markers are the facts ("per the amounts set out in Exhibit A")
            truth, said = _reference_facts(exp), said | _reference_facts(pred)
        if not truth or not truth <= said or len(said) > 3 * len(truth):
            continue
        if not _text_triggers(exp, field) <= _text_triggers(pred, field):
            continue
        scoped_predicted[field] = exp
        notes[field] = "free_text_facts_match"
    return scoped_expected, scoped_predicted, notes


# --- SHF-033: a party named with its role in the agreement is that party ---------------------------
#: List fields whose items are contracting parties by legal name (LABELING_GUIDE: a role is not part
#: of the name).
PARTY_ROLE_FIELDS: dict[str, tuple[str, ...]] = {"contract": ("parties",), "merger_agreement": ("parties",)}
#: ``<name>, as <Role>[, <Role> and <Role>]`` with every role word capitalised.
_PARTY_ROLE = re.compile(r"^(?P<name>.+?),\s+as\s+(?:the\s+)?"
                         r"(?P<role>[A-Z][\w-]*(?:(?:,\s*|\s+and\s+|\s+)[A-Z][\w-]*){0,6})\s*$")


def _party_key(name: Any) -> str:
    return re.sub(r"\s+", " ", str(name or "")).strip(" .,;").casefold()


def strip_party_roles(
    doc_type: str | None,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-033: a predicted party ``VERIZON ABS LLC, as Depositor`` is the truth party ``VERIZON ABS LLC``.

    The specialist copies a preamble's ``<name>, as <Role>``; the label holds the legal name, so the
    item scored as a miss and a false positive. A predicted item loses a trailing ``, as <Role>`` only
    when the name left equals a truth party (case and spacing aside) and the whole item does not; a
    truth party that carries its role, other fields and other classes keep the Dojo score.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    for field in PARTY_ROLE_FIELDS.get(str(doc_type or "").strip(), ()):
        truth, said = scoped_expected.get(field), scoped_predicted.get(field)
        if not isinstance(truth, list) or not isinstance(said, list):
            continue
        keys = {_party_key(t) for t in truth if isinstance(t, str)}
        changed = False
        items = []
        for item in said:
            match = _PARTY_ROLE.match(item) if isinstance(item, str) else None
            if match and _party_key(item) not in keys and _party_key(match.group("name")) in keys:
                item, changed = match.group("name"), True
            items.append(item)
        if changed:
            scoped_predicted[field] = items
            notes[field] = "party_role_descriptor"
    return scoped_expected, scoped_predicted, notes


# --- SHF-034: free text that differs from its truth only in filler words is a match ------------------
FILLER_FREE_TEXT_FIELDS: dict[str, tuple[str, ...]] = {
    "contract": ("dispute_forum", "territory", "renewal_terms", "term_length", "termination_notice_period",
                 "payment_terms"),
}
#: Words that carry no term of the clause: articles, auxiliaries, the agreement itself, "basis"
#: ("on a nationwide basis") and a leading "unless". Never a negation, conjunction or number.
_FILLER_WORDS = frozenset({
    "a", "an", "the", "this", "that", "such", "its", "their", "of", "on", "basis", "be", "is", "are",
    "may", "shall", "will", "agreement", "unless", "hereof", "herein", "hereunder",
})
#: The procedural rules an arbitral forum sits under ("under its Rules of Arbitration"): not the forum.
_FORUM_RULES_TAIL = re.compile(
    r"[,;]?\s*\b(?:under|in\s+accordance\s+with|pursuant\s+to)\s+(?:the\s+|its\s+)?(?:[\w.&'-]+\s+){0,6}?"
    r"rules\b(?:\s+of\s+(?:the\s+)?[\w.&'-]+(?:\s+[\w.&'-]+){0,5}?)?\s*\.?\s*$", re.I)


#: A term's default start (the Effective Date, the date hereof or of this Agreement, execution) is not
#: its duration; a start at another event ("from the First Commercial Sale") is.
_TERM_DEFAULT_START = re.compile(
    r"\b(?:(?:shall\s+)?(?:commenc\w*|begin\w*|start\w*)\s+)?(?:on|from|as\s+of)\s+(?:the\s+)?"
    r"(?:effective\s+date|date\s+hereof|date\s+of\s+(?:this|the)\s+agreement|execution(?:\s+date)?"
    r"|date\s+of\s+execution)\b", re.I)
#: A term that states no end: indefinite, perpetual, or until the agreement is terminated.
_OPEN_ENDED_TERM = re.compile(
    r"\b(?:indefinite(?:ly)?|perpetu(?:al|ally|ity)|no\s+fixed\s+(?:term|duration|end)"
    r"|until\s+(?:the\s+date\s+)?(?:(?:this|the)\s+agreement\s+is\s+|it\s+is\s+)?terminated)\b", re.I)
#: A bracketed note after a predicted territory that only names it ("(Town of Vinton)"): no list,
#: negation or exclusion word, so it neither adds nor removes territory.
_TERRITORY_APPOSITIVE = re.compile(
    r"\s*\((?![^)]*\b(?:and|or|not|except|excluding|including|other|outside|but|plus)\b)[^()]{1,60}\)\s*$", re.I)


def _filler_tokens(text: Any, field: str) -> frozenset[str]:
    raw = str(text or "")
    if field == "dispute_forum":
        raw = _FORUM_RULES_TAIL.sub("", raw)
    folded = re.sub(r"['\u2019]s\b", " ", _fold_fact_numbers(raw))
    return frozenset(re.findall(r"[a-z0-9]+", folded))


def credit_filler_free_text(
    doc_type: str | None,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-034: contract free text whose words differ from the truth's only in filler is a match.

    Token overlap scored "nationwide basis" against "nationwide" at 0.67 and a renewal clause without
    its leading "unless" at 0.83. A prediction is credited (it takes the truth) when the two word sets
    differ only by ``_FILLER_WORDS``, share a word that is not filler, state the same facts
    (``_text_facts``) and the same field triggers (``_text_triggers``). A dispute forum is compared
    without a trailing procedural-rules clause ("under its Rules of Arbitration"); a predicted
    territory without a bracketed appositive that names it ("(Town of Vinton)"); a term without its
    default start (``_TERM_DEFAULT_START``), and two open-ended terms that state no fact
    ("indefinite period", "until the date this Agreement is terminated") are a match. A missing
    territory, route, court or negation is not filler, so those keep the Dojo score; so do other
    fields and classes. The raw side keeps the token overlap.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    for field in FILLER_FREE_TEXT_FIELDS.get(str(doc_type or "").strip(), ()):
        exp, pred = scoped_expected.get(field), scoped_predicted.get(field)
        if not isinstance(exp, str) or not isinstance(pred, str) or not pred.strip() or exp.strip() == pred.strip():
            continue
        exp_cmp, pred_cmp = exp, pred
        if field == "territory":
            pred_cmp = _TERRITORY_APPOSITIVE.sub("", pred_cmp)
        if field == "term_length":
            exp_cmp, pred_cmp = _TERM_DEFAULT_START.sub(" ", exp_cmp), _TERM_DEFAULT_START.sub(" ", pred_cmp)
        if _text_facts(exp_cmp) != _text_facts(pred_cmp) or _text_triggers(exp, field) != _text_triggers(pred, field):
            continue
        # open-ended on both sides, and neither states a number (a garbled "1.5t January 2013" is not
        # a fact _text_facts reads, but it is an end)
        open_ended = (field == "term_length"
                      and not any(re.search(r"\d", _fold_fact_numbers(x)) for x in (exp_cmp, pred_cmp))
                      and bool(_OPEN_ENDED_TERM.search(exp_cmp)) and bool(_OPEN_ENDED_TERM.search(pred_cmp)))
        truth, said = _filler_tokens(exp_cmp, field), _filler_tokens(pred_cmp, field)
        if not open_ended and (not (truth ^ said) <= _FILLER_WORDS or not (truth & said) - _FILLER_WORDS):
            continue
        scoped_predicted[field] = exp
        notes[field] = "free_text_filler_match"
    return scoped_expected, scoped_predicted, notes


# --- SHF-032: an amended provision is identified by its article and section ----------------------
#: Corporate list fields whose items are charter provisions, labelled as the operative preamble.
PROVISION_REFERENCE_FIELDS: tuple[str, ...] = ("amended_provisions",)
_PROVISION_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9,
                    "x": 10, "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15, "xvi": 16,
                    "xvii": 17, "xviii": 18, "xix": 19, "xx": 20}
_PROVISION_CARDINALS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
                        "eighteen", "nineteen", "twenty")
_PROVISION_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth",
                       "ninth", "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth",
                       "sixteenth", "seventeenth", "eighteenth", "nineteenth", "twentieth")
_PROVISION_NUMBER = rf"(\d+|[ivx]+|{'|'.join(_PROVISION_CARDINALS)}|{'|'.join(_PROVISION_ORDINALS)})"
_PROVISION_ARTICLE = re.compile(rf"\barticle\s+{_PROVISION_NUMBER}\b")
_PROVISION_ORDINAL_ARTICLE = re.compile(rf"\b({'|'.join(_PROVISION_ORDINALS)})\s+article\b")
#: A section's subdivisions (``4.2``, ``A(4)``, ``IV(A)(1)``): kept, so Sections 4.2 and 4.3 differ.
_PROVISION_SUBDIVISION = r"(?:\.[a-z0-9]{1,3}|\s*\([a-z0-9]{1,3}\))*"
_PROVISION_SECTIONS = (
    re.compile(rf"\barticle\s+[^\s(]+?\s*(\([a-z0-9]{{1,3}}\){_PROVISION_SUBDIVISION})"),
    re.compile(rf"\bsection\s+([a-z0-9]{{1,3}}{_PROVISION_SUBDIVISION})(?![a-z0-9])"),
    re.compile(rf"\bparagraph\s+([a-z]{_PROVISION_SUBDIVISION})(?![a-z0-9])"),
)
_PROVISION_COUNT = re.compile(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{4,}\b")


def _provision_number(token: str) -> int | None:
    token = token.lower()
    if token.isdigit():
        return int(token)
    if token in _PROVISION_ROMAN:
        return _PROVISION_ROMAN[token]
    for words in (_PROVISION_CARDINALS, _PROVISION_ORDINALS):
        if token in words:
            return words.index(token) + 1
    return None


def _provision_reference(text: Any) -> tuple[int | None, tuple[str, ...] | None] | None:
    """The article number and section path an item names (``Article FOURTH`` and ``Article IV`` are 4;
    ``Article IV, Section A`` and ``Article IV(A)`` have section ``("a",)``, ``Section 4.2`` is
    ``("4", "2")`` and ``Section A(4)`` is ``("a", "4")``), or None when it names neither."""
    lowered = str(text or "").lower()
    match = _PROVISION_ARTICLE.search(lowered) or _PROVISION_ORDINAL_ARTICLE.search(lowered)
    article = _provision_number(match.group(1)) if match else None
    found = next((m.group(1) for m in (p.search(lowered) for p in _PROVISION_SECTIONS) if m), None)
    section = tuple(re.findall(r"[a-z0-9]+", found)) if found else None
    return (article, section) if article is not None or section is not None else None


def _provision_counts(text: Any) -> set[int]:
    """The share counts an item states: numbers of four or more digits, commas dropped."""
    return {int(n.replace(",", "")) for n in _PROVISION_COUNT.findall(str(text or ""))}


def _same_provision(expected: Any, predicted: Any) -> bool:
    """True when ``predicted`` names ``expected``'s article (or, with no article, its exact section), any
    section both state agrees (one may stop at a level the other subdivides: ``Section A`` and
    ``Section A(4)`` agree, ``Section 4.2`` and ``Section 4.3`` do not), and it states every share count
    ``expected`` states."""
    want, said = _provision_reference(expected), _provision_reference(predicted)
    if want is None or said is None:
        return False
    (article, section), (said_article, said_section) = want, said
    if article is not None and said_article != article:
        return False
    if article is None and (section is None or said_section != section):
        return False
    if section and said_section and section[:len(said_section)] != said_section[:len(section)]:
        return False
    return _provision_counts(expected) <= _provision_counts(predicted)


def pair_amended_provisions(
    doc_type: str | None,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-032: an amended provision that names the same article (and section) is the same item.

    The catalog labels quote the operative preamble (``The first sentence of Article 4 ... is
    hereby amended in its entirety to read as follows``), the Dojo's own example form, while the
    specialist states the provision and its change (``Article 4: authorized shares set at
    125,000,000``), so a correct item scored 0 on token overlap. Each truth item, in order, takes
    the first unpaired predicted item that is the same provision (``_same_provision``: the article
    number folded from digits, Roman numerals and number or ordinal words; the section where both
    state one; every share count the truth states), and that predicted item is given the truth
    item's text. Only a whole match is credited: every truth item pairs and no predicted item naming
    another provision is left over (a predicted item naming none, such as a name change, may stay
    unpaired). Otherwise, and for other fields and classes, the Dojo score stands. The raw side
    keeps the token overlap.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    if str(doc_type or "").strip() != "corporate_record":
        return scoped_expected, scoped_predicted, notes
    for field in PROVISION_REFERENCE_FIELDS:
        truth, said = scoped_expected.get(field), scoped_predicted.get(field)
        if not isinstance(truth, list) or not isinstance(said, list) or not truth or not said:
            continue
        paired = list(said)
        used: set[int] = set()
        for item in truth:
            for j, candidate in enumerate(said):
                if j not in used and isinstance(candidate, str) and _same_provision(item, candidate):
                    used.add(j)
                    paired[j] = item
                    break
        # The labels carry no content (the preamble only), so a provision's identity is all that is
        # checked: credit only a whole match. Every truth item pairs and no predicted item naming
        # another provision is left over; otherwise one shared "Article IV" item would credit
        # another document's answer (shuffled-document control: mean 0.02 raw, 0.30 item by item,
        # 0.08 whole). Two documents that both amend only Article IV still match: content labels fix that.
        leftover = [j for j, candidate in enumerate(said) if j not in used and _provision_reference(candidate)]
        if len(used) != len(truth) or leftover:
            continue
        if paired != said:
            scoped_predicted[field] = paired
            notes[field] = "provision_reference_match"
    return scoped_expected, scoped_predicted, notes


MAUD_FIELD = "maud_clauses"
#: The suite builds the maud_clauses field from the label map, so both leave the schema pair.
MAUD_KEYS = (MAUD_FIELD, "maud_clause_labels")


def drop_maud_field(
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-020: drop the MAUD answers from both sides of a merger schema headline.

    The suite scores them as the ``maud_clauses`` field (built from ``maud_clause_labels``); they
    are scored once instead, as ``maud_accuracy`` beside the headline, which reads the row's
    unscoped truth. The note names the field under ``subclass_unscored`` when the truth carried it.
    """
    expected = dict(expected or {})
    predicted = dict(predicted or {})
    notes = ({MAUD_FIELD: "scored_as_maud_accuracy"}
             if any(key in expected for key in MAUD_KEYS) else {})
    for key in MAUD_KEYS:
        expected.pop(key, None)
        predicted.pop(key, None)
    return expected, predicted, notes


#: SHF-021: the CUAD answers and the subclass-derived family leave a contract schema pair.
CUAD_KEYS = ("cuad_clauses", "cuad_clause_labels", "cuad_family")


def drop_cuad_fields(
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-021: drop the CUAD fields from both sides of a contract entity-schema headline.

    The clauses are scored once, as ``cuad_presence_f1`` beside the headline, which reads the
    row's unscoped truth and prediction. ``cuad_family`` follows the subclass, which routing
    scores. Notes name each field the truth carried under ``subclass_unscored``.
    """
    expected = dict(expected or {})
    predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    if "cuad_clauses" in expected or "cuad_clause_labels" in expected:
        notes["cuad_clauses"] = "scored_as_cuad_f1"
    if "cuad_family" in expected:
        notes["cuad_family"] = "follows_subclass"
    for key in CUAD_KEYS:
        expected.pop(key, None)
        predicted.pop(key, None)
    return expected, predicted, notes


def drop_disagreed_fields(
    fields: Iterable[str],
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Remove ``fields`` from both sides only when they disagree.

    The same rule as a subclass-schema drop: both empty, or the same stated value, stays so a
    correct answer keeps its credit. A miss or a false positive on a field the subclass does not
    request is neither. Notes name each field removed.
    """
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    notes: dict[str, str] = {}
    for field in sorted(set(fields)):
        if field not in scoped_expected and field not in scoped_predicted:
            continue
        exp_value = scoped_expected.get(field)
        pred_value = scoped_predicted.get(field)
        if (_blank(exp_value) and _blank(pred_value)) or _same_value(exp_value, pred_value):
            continue
        notes[field] = "not_in_subclass_schema"
        scoped_expected.pop(field, None)
        scoped_predicted.pop(field, None)
    return scoped_expected, scoped_predicted, notes


# --- SHF-025: sandbox schema extensions -------------------------------------------------------

#: Why a labelled extension field was left unscored: the specialist was never asked for it (a fallback
#: extraction keeps the vendored class schema).
EXTENSION_NOT_REQUESTED = "schema_extension_not_requested"
#: The stored pipeline result's record of the extension fields the extraction was asked for (HF-023
#: writes it at set-up, ``subclass_extraction.record_choice``): a list, empty on a fallback.
EXTENSIONS_REQUESTED = _schema_extensions.RECORD_KEY


def requested_extensions(
    doc_type: str,
    record: Any,
    predicted: Mapping[str, Any] | None,
) -> frozenset[str]:
    """SHF-025: the class's extension fields the extraction was asked for.

    ``record`` is the row's :data:`EXTENSIONS_REQUESTED` list, which decides: a requested field
    whose key a later stage dropped is still requested (scored as a miss). A row written before
    the record existed (``record`` None, or not a list) falls back to the key-presence inference
    (``normalize_extraction`` writes every requested key), so old run items re-score identically.
    """
    from mailroom_sandbox import schema_extensions

    names = schema_extensions.field_types(doc_type)
    if isinstance(record, (list, tuple, set, frozenset)):
        return frozenset(str(name) for name in record) & frozenset(names)
    return frozenset(name for name in names if name in (predicted or {}))


def drop_schema_extensions(
    doc_type: str,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The pair without the class's sandbox schema extensions: what the Dojo pin's schema scores.

    The raw side, and the headline wherever SHF-025 is off, score the row as they did before the
    extension existed: the pin would otherwise score the unknown key with a guessed type.
    """
    from mailroom_sandbox import schema_extensions

    names = schema_extensions.field_types(doc_type)
    return ({k: v for k, v in (expected or {}).items() if k not in names},
            {k: v for k, v in (predicted or {}).items() if k not in names})


def score_schema_extensions(
    doc_type: str,
    suite: Any,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
    record: Any = None,
) -> tuple[Any, dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-025: ``(suite, expected, predicted, notes)`` with the extension fields scored as typed.

    An extension field (merger ``agreement_date``, a ``date``) is scored only where the truth
    labels it (a value, or a documented absence SHF-001 restored) and the specialist was asked for
    it (:func:`requested_extensions` of the row's ``record``; a requested key the prediction lacks
    is scored as a null, a miss). Otherwise it leaves both sides, so a row without the label, or
    an extraction that was never asked, scores exactly as before; a labelled field left out for
    the second reason is named in the notes. The returned suite is a copy whose ``field_types``
    also type the scored fields; the vendored suite object is never changed. Without a suite
    nothing can type the field, so it is dropped.
    """
    import dataclasses

    from mailroom_sandbox import schema_extensions

    types = schema_extensions.field_types(doc_type)
    scoped_expected = dict(expected or {})
    scoped_predicted = dict(predicted or {})
    asked = requested_extensions(doc_type, record, scoped_predicted)
    notes: dict[str, str] = {}
    scored: dict[str, str] = {}
    for name, kind in types.items():
        if suite is not None and name in scoped_expected and name in asked:
            scored[name] = kind
            scoped_predicted.setdefault(name, None)
            continue
        if name in scoped_expected and suite is not None:
            notes[name] = EXTENSION_NOT_REQUESTED
        scoped_expected.pop(name, None)
        scoped_predicted.pop(name, None)
    if scored:
        suite = dataclasses.replace(suite, field_types={**(suite.field_types or {}), **scored})
    return suite, scoped_expected, scoped_predicted, notes


# --- SHF-035: a core row is scored on its requested fields ------------------------------------

#: Why a label of a core row was left unscored: its extraction was never asked for the field.
NOT_REQUESTED = "not_requested"
#: The stored pipeline result's record of the fields of the schema a core run's specialist was sent
#: (HF-064, ``subclass_extraction._record_requested``), the core list version beside it and the extraction
#: class the request was set up for. All are absent on a full-schema run; older core rows have no class.
FIELDS_REQUESTED = _schema_extensions.REQUESTED_KEY
CORE_MARKER_KEY = _schema_extensions.CORE_KEY
FIELDS_CLASS = _schema_extensions.CLASS_KEY
#: The first core list version (frozen as #603 shipped it); kept as the default a row without a version means.
CORE_MARKER = "v1"
#: Every core list version SHF-035 scores, with its committed list (each a ``file:`` target): a misclassified
#: core row is scored on its true class's core from the list of the row's own version (ADR-0002: v1 stays
#: unchanged, v2 follows mailroom-dojo's derived schemas).
CORE_LISTS: dict[str, str] = {
    "v1": "config/extraction/core_fields_v1.json",
    "v2": "config/extraction/core_fields_v2.json",
}
CORE_MARKERS = frozenset(CORE_LISTS)
CORE_LIST = CORE_LISTS[CORE_MARKER]
_CORE_LIST_CACHE: dict[str, Mapping[str, Any]] = {}
#: Each class's own clause track, kept on a core row (the extraction side's ``CLAUSE_FIELDS``): the
#: predicted clause list and the unit truth it is scored against. Other classes keep no clause field.
CORE_CLAUSE_FIELDS: dict[str, frozenset[str]] = {
    "contract": frozenset({"cuad_clauses", "cuad_clause_labels"}),
    "merger_agreement": frozenset({"maud_clauses", "maud_clause_labels"}),
}
#: Clause fields of any class: on a core row, one outside the document's own track leaves both sides.
_ALL_CLAUSE_FIELDS = frozenset().union(*CORE_CLAUSE_FIELDS.values())


def wrong_class(doc_type: str, record: Any, marker: Any, record_class: Any) -> bool:
    """SHF-035: a core row whose request was set up for another class than its true class (a sorter error).

    False for a row that is not a core row, and for an older core row whose record carries no class.
    """
    if not isinstance(marker, str) or marker not in CORE_MARKERS or not isinstance(record, (list, tuple)):
        return False
    stored = str(record_class or "").strip()
    return bool(stored) and stored != str(doc_type or "").strip()


def _class_core(doc_type: str, marker: str = CORE_MARKER) -> frozenset[str] | None:
    """The class core of ``doc_type`` in the committed core list of version ``marker`` (no add-on), or None
    for an unlisted class."""
    from mailroom_sandbox.core_fields import core_field_names, read_core_fields

    rel = CORE_LISTS[marker]
    path = data_path(rel)
    if path is None:
        raise FileNotFoundError(rel)
    # Cached by the file's bytes, not its name: a rebuilt list is read again in the same process (a long
    # experiment launch, a rescore after a pull), never scored from the list an earlier run loaded.
    data = path.read_bytes()
    key = hashlib.sha256(data).hexdigest()
    lists = _CORE_LIST_CACHE.get(key)
    if lists is None:
        lists = _CORE_LIST_CACHE.setdefault(key, read_core_fields(path)[0])
    if doc_type not in (lists.get("classes") or {}):
        return None
    return core_field_names(lists, doc_type, None, confident=False)


def requested_fields(doc_type: str, record: Any, marker: Any, record_class: Any = None) -> frozenset[str] | None:
    """SHF-035: the fields a core row is scored on, or None when the row is not a core row.

    A core row carries the core marker (:data:`CORE_MARKER`) and a :data:`FIELDS_REQUESTED` list; it
    is scored on that list plus its class's own clause track (:data:`CORE_CLAUSE_FIELDS`). Any other
    row (no marker, another version, or no list) is a full-schema row: None, every field as before.
    ``record_class`` is the stored class the request was set up for (:data:`FIELDS_CLASS`). When it is
    not the row's true class ``doc_type`` (:func:`wrong_class`), the record asked for another class's
    fields, so the row is scored on its true class's class core (no add-on) and clause track instead:
    every label there is a miss, as on a full row. A true class the core list does not carry would have
    been sent its whole schema, so that row is scored as a full row (None).
    """
    if not isinstance(marker, str) or marker not in CORE_MARKERS or not isinstance(record, (list, tuple)):
        return None
    cls = str(doc_type or "").strip()
    clause = CORE_CLAUSE_FIELDS.get(cls, frozenset())
    if wrong_class(doc_type, record, marker, record_class):
        core = _class_core(cls, marker)
        return None if core is None else core | clause
    return frozenset(str(name) for name in record) | clause


def not_extraction_field(name: str) -> bool:
    """Annotation metadata and corpus extras on the pair, never an extraction field (``gt_presence``,
    ``content_topic``, ``label_evidence`` ...): SHF-035 leaves them where they are."""
    from mailroom_sandbox.eval.extraction_scope import NON_EXTRACTION_KEEP

    return name == "gt_presence" or (name in NON_EXTRACTION_KEEP and name not in _ALL_CLAUSE_FIELDS)


def no_requested_truth(doc_type: str, expected: Mapping[str, Any] | None, record: Any, marker: Any,
                       record_class: Any = None) -> bool:
    """SHF-035: a core row whose (requested) truth holds no extraction field, so it is unscored, not zero.

    Always False on a full-schema row (:func:`requested_fields` is None), whatever its truth holds: the
    scorer and the gate diagnosis both ask this, so neither changes a full row's result. Also False on a
    misclassified core row (:func:`wrong_class`): a sorter error is a zero, as on a full row, never None.
    """
    if requested_fields(doc_type, record, marker, record_class) is None:
        return False
    if wrong_class(doc_type, record, marker, record_class):
        return False
    return all(not_extraction_field(name) for name in (expected or {}))


def score_requested_fields(
    doc_type: str,
    expected: Mapping[str, Any] | None,
    predicted: Mapping[str, Any] | None,
    record: Any,
    marker: Any,
    record_class: Any = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """SHF-035: ``(expected, predicted, notes)`` of a core row, restricted to its requested fields.

    A no-op (the same pair, no notes) unless the row is a core row (:func:`requested_fields`). Then
    every extraction field outside the requested set and the class's own clause track leaves both
    sides: an unrequested label is not truth for a read that was never asked for it, and a value the
    pipeline back-filled without being asked (``enrich_extraction``'s ``claim_type``, ``intent`` ...)
    is not a prediction. A dropped truth field is named :data:`NOT_REQUESTED` in the notes when it is
    labelled (a value, or a documented absence: outside corporate records the scoped truth keeps no
    other blank, on a corporate record its ``gt_presence`` says so) and its presence becomes
    ``pending_annotation``, so the Dojo's corporate alignment never scores it as expected empty.
    ``record_class`` (the stored class of the request) moves a misclassified row onto its true class's
    core (:func:`requested_fields`).
    """
    keep = requested_fields(doc_type, record, marker, record_class)
    if keep is None:
        return dict(expected or {}), dict(predicted or {}), {}
    scoped_expected = dict(expected or {})
    presence = presence_map(scoped_expected)
    corporate = str(doc_type or "").strip() == "corporate_record"
    dropped = sorted(name for name in scoped_expected if name not in keep and not not_extraction_field(name))
    notes = {name: NOT_REQUESTED for name in dropped
             if not _blank(scoped_expected[name]) or not corporate or presence.get(name) == DOCUMENTED_ABSENCE}
    _mark_pending(scoped_expected, dropped)
    scoped_predicted = {k: v for k, v in (predicted or {}).items() if k in keep or not_extraction_field(k)}
    return scoped_expected, scoped_predicted, notes


# --- suite event counts (no score changes) -----------------------------------------------------

# The Dojo's detailed suite payload builds its P/R/F1 from a full count bundle (``tp``/``fp``/``fn``)
# on the pair it actually scored (after alignment, peel and the blank-label drop), then keeps only
# the rates (``prf_bundle_keys``). A capture of that bundle returns the suite's own counts, never a
# recount on a different pair. The wrapper is a passthrough: it records only inside
# :func:`suite_event_counts`, and the rates it returns are the Dojo's.
_PRF_CAPTURE: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar(
    "sandbox_suite_prf_capture", default=None)
_PRF_MARK = "_sandbox_prf_capture"
_COUNT_KEYS = ("tp", "fp", "fn")


def _install_prf_capture() -> None:
    try:
        from llm_dojo_scoring.scoring import extraction_metrics as em
    except Exception as exc:  # noqa: BLE001
        _log.debug("extraction metrics unavailable: %s", exc)
        return
    with _INSTALL_LOCK:
        original = em.prf_bundle_keys
        if getattr(original, _PRF_MARK, False):
            return

        @functools.wraps(original)
        def prf_bundle_keys(prf: Mapping[str, Any]) -> dict[str, Any]:
            sink = _PRF_CAPTURE.get()
            if sink is not None:
                sink.append(dict(prf))
            return original(prf)

        setattr(prf_bundle_keys, _PRF_MARK, True)
        em.prf_bundle_keys = prf_bundle_keys


@contextlib.contextmanager
def suite_event_counts() -> Iterator[list[dict[str, Any]]]:
    """Collect the count bundles the Dojo suite builds its P/R/F1 from, for one scoring call."""
    _install_prf_capture()
    sink: list[dict[str, Any]] = []
    token = _PRF_CAPTURE.set(sink)
    try:
        yield sink
    finally:
        _PRF_CAPTURE.reset(token)


def captured_event_counts(sink: Sequence[Mapping[str, Any]], result: Any) -> dict[str, int]:
    """``tp``/``fp``/``fn`` of the bundle a detailed suite ``result`` carries, else ``{}``.

    The payload is built from the suite's last bundle, so that one must carry the result's own
    precision, recall and F1. A result that already has counts, a bundle without integer counts or
    one whose rates differ from the result's yields nothing.
    """
    if not sink or not isinstance(result, Mapping) or any(k in result for k in _COUNT_KEYS):
        return {}
    bundle = sink[-1]
    counts = {k: bundle.get(k) for k in _COUNT_KEYS}
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in counts.values()):
        return {}
    for key in ("extraction_precision", "extraction_recall", "extraction_f1"):
        if bundle.get(key) != result.get(key):
            return {}
    return counts


# --- SHF-001: documented absences and hallucination -------------------------------------------

def presence_map(expected: Mapping[str, Any] | None) -> dict[str, str]:
    raw_presence = (expected or {}).get("gt_presence")
    if isinstance(raw_presence, str):
        try:
            raw_presence = json.loads(raw_presence) if raw_presence.strip() else {}
        except json.JSONDecodeError:
            return {}
    return {str(k): str(v) for k, v in (raw_presence or {}).items()} if isinstance(raw_presence, Mapping) else {}


def documented_absent_fields(doc_type: str, expected: Mapping[str, Any] | None) -> list[str]:
    """In-schema fields the truth states are absent (``gt_presence`` documented absence, empty value)."""
    from mailroom_sandbox.eval.extraction_scope import _allowed_fields, is_empty_gt

    allowed = _allowed_fields(doc_type)
    pres = presence_map(expected)
    return sorted(f for f, code in pres.items()
                  if code == DOCUMENTED_ABSENCE and (allowed is None or f in allowed)
                  and is_empty_gt((expected or {}).get(f)))


def restore_documented_absences(doc_type: str, raw_expected: Mapping[str, Any] | None,
                                scoped_expected: dict[str, Any]) -> dict[str, Any]:
    """SHF-001: put the documented-absent fields the scoping seam dropped back as labelled empty."""
    out = dict(scoped_expected)
    for f in documented_absent_fields(doc_type, raw_expected):
        out.setdefault(f, "")
    return out


def hallucination_counts(doc_type: str, raw_expected: Mapping[str, Any] | None,
                         scoped_predicted: Mapping[str, Any]) -> dict[str, Any]:
    """A hallucination is a stated value on a field the truth documents as absent."""
    from mailroom_sandbox.eval.extraction_scope import is_empty_gt

    absent = documented_absent_fields(doc_type, raw_expected)
    hits = [f for f in absent if not is_empty_gt(scoped_predicted.get(f))]
    return {"n_documented_absent": len(absent), "n_hallucinated": len(hits),
            "hallucinated_fields": hits,
            "hallucination_rate": round(len(hits) / len(absent), 4) if absent else None}


# --- SHF-010: truth precedence ----------------------------------------------------------------

def revert_truth_overrides(expected: Mapping[str, Any], overrides: Mapping[str, Any] | None) -> dict[str, Any]:
    """The expected fields as they were before SHF-010 replaced interim values (the raw truth)."""
    out = dict(expected)
    cells = (overrides or {}).get("SHF-010") or {}
    if not cells:
        return out
    pres = presence_map(out)
    for field, cell in cells.items():
        out[field] = cell.get("interim")
        if "interim_presence" in cell:
            pres[field] = cell["interim_presence"]
    if pres:
        out["gt_presence"] = json.dumps(pres, sort_keys=True)
    return out


# --- SHF-015: stale Hub labels are not truth ---------------------------------------------------

#: The row markers each label overlay writes, naming the fields it supplied (``interim_labels``,
#: ``gold_labels.apply_near_gold``, ``staged_overlay``); ``gold_audit.label_source`` reads the same.
OVERLAY_MARKERS: tuple[str, ...] = ("interim_labels", "near_gold_labels", "staged_overlay")
_975eb8e5fa53a6a477a41ced368030cef37bd2ca13f2c0e8c29e21619973f9c7 = "pending_annotation"


def overlay_fields(row: Mapping[str, Any] | None) -> frozenset[str]:
    """The fields a label overlay (interim, near-gold or staged) supplied on this prepared row.

    Read from the markers the overlays write (a mapping, or the JSON string a parquet shard
    carries). A staged row marked ``stale`` lists no field. Same provenance as
    ``gold_audit.label_source`` / ``job.gate_causes._overlay_supplied``.
    """
    out: set[str] = set()
    for key in OVERLAY_MARKERS:
        marker = (row or {}).get(key)
        if isinstance(marker, str):
            try:
                marker = json.loads(marker) if marker.strip() else None
            except json.JSONDecodeError:
                marker = None
        if isinstance(marker, Mapping):
            fields = marker.get("fields") or ()
            if isinstance(fields, str):  # one field name, never its characters
                fields = (fields,)
            elif not isinstance(fields, (list, tuple, set, frozenset)):
                fields = ()
            out.update(str(f) for f in fields)
    return frozenset(out)


#: Stale reasons an overlay listing may keep. A reviewed intent still carries
#: ``intent_source: heuristic``, so that reason alone is not proof the value is the Hub template.
_OVERLAY_KEEP_REASONS = frozenset({"intent_heuristic"})


def _keyword_strings(value: Any) -> list[str]:
    """Keyword texts from a list or a JSON list string. Other strings stay one keyword."""
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                return [text] if text else []
        else:
            return [text] if text else []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _record_title_templates(doc_type: str, fields: Mapping[str, Any]) -> dict[str, str]:
    """Corporate titles that are exactly ``<keyword> of <keyword>`` and nothing else.

    The Dojo's corporate template mark is the SEC EDGAR exhibit note, so a Hub title such as
    ``Charter amendment of ARTES MEDICAL INC.`` with those two strings as its keywords stays
    scored. The production slice's corporate rows are all this shape. A real summary does not
    equal the two keywords joined by ``of``.
    """
    if str(doc_type or "").strip() != "corporate_record":
        return {}
    keywords = _keyword_strings(fields.get("keywords"))
    subject = str(fields.get("subject_matter") or "").strip()
    if len(keywords) != 2 or not subject:
        return {}
    left, right = keywords
    titles = {f"{left} of {right}", f"{left} of {right}.", f"{right} of {left}", f"{right} of {left}."}
    if subject not in titles:
        return {}
    return {"subject_matter": "subject_matter_record_title", "keywords": "keywords_record_title"}


def drop_stale_hub_truth(doc_type: str, expected: Mapping[str, Any] | None,
                         keep: Iterable[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """SHF-015: ``(expected, dropped)`` with the Hub labels the Dojo's label policy calls stale removed.

    The policy is the vendored ``llm_dojo_scoring.schemas.label_policy.stale_hub_labels``: a
    heuristic ``intent`` (``intent_source == "heuristic"``), and the templated ``subject_matter`` /
    metadata ``keywords`` of corporate records and correspondence. An overlay listing keeps a
    field only when its stale reason is ``intent_heuristic`` (a reviewed intent leaves that
    source flag). A template or metadata-keyword value the policy still names is dropped even
    if the overlay lists the field: the staged overlay often only strips a mailbox path and
    leaves the topic tag. A corporate record-title pair is dropped the same way. A dropped
    field's ``gt_presence`` code becomes ``pending_annotation`` (unlabelled), as
    ``drop_stale_hub_labels`` does, so SHF-001 never restores it as an expected-empty field.
    """
    from llm_dojo_scoring.schemas.label_policy import stale_hub_labels

    out = dict(expected or {})
    kept = set(keep)
    found = stale_hub_labels(doc_type, out)
    if not isinstance(found, Mapping):  # no stale labels (None or any other shape), never an error
        found = {}
    found = dict(found)
    found.update(_record_title_templates(doc_type, out))
    dropped = {f: why for f, why in found.items()
               if f not in kept or why not in _OVERLAY_KEEP_REASONS}
    if not dropped:
        return out, {}
    _mark_pending(out, dropped)
    return out, dict(sorted(dropped.items()))


# --- SHF-019: correspondence header truth the text does not show ------------------------------

#: The reviewed interim labels whose ``original_header`` lines SHF-019 reads (its ``file:`` target).
HEADER_REVIEWS = "data/labels/review/interim_reviews.jsonl"
#: The correspondence entity fields the interim overlay restores from the original email header
#: (``interim_labels`` basis ``original_header``).
HEADER_FIELDS: tuple[str, ...] = ("sender", "recipient", "additional_recipients", "communication_date")
HEADER_UNSEEN = "header_unseen"
_HEADER_CACHE: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}


def _pinned_file_sha(fix_id: str, rel: str) -> str | None:
    """The sha256 the fix ``fix_id`` pins for the data file ``rel``, or None."""
    fix = _BY_ID.get(fix_id)
    return next((sha for name, sha in (fix.targets if fix else ()) if name == f"{FILE_TARGET}{rel}"), None)


def header_reviews() -> dict[tuple[str, str], dict[str, Any]]:
    """``{(doc_id, field): {"value", "headers"}}`` of the reviewed ``original_header`` correspondence labels.

    Empty when the file is missing (SHF-019 is then ``unavailable`` and not applied). Read like
    SHF-013's corrections: once, its sha256 must equal SHF-019's pinned fingerprint, and the parsed
    table is cached by that hash, so an edited file raises instead of scoring new truth under the
    old fingerprint, and so does a file that disappears after SHF-019 was validated as current.
    """
    path = data_path(HEADER_REVIEWS)
    if path is None or not path.is_file():
        if _STATUS.get("SHF-019") == "current":
            raise RuntimeError(f"{HEADER_REVIEWS} disappeared after SHF-019 was validated; restore it")
        return {}
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    pinned = _pinned_file_sha("SHF-019", HEADER_REVIEWS)
    if pinned is not None and digest != pinned:
        raise RuntimeError(f"{HEADER_REVIEWS} changed since SHF-019 was validated "
                           f"(sha256 {digest[:12]}, pinned {pinned[:12]}); re-review it and update the fingerprint")
    if digest not in _HEADER_CACHE:
        entries: dict[tuple[str, str], dict[str, Any]] = {}
        for line in raw.decode("utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            if (entry.get("basis") != "original_header" or entry.get("doc_class") != "correspondence"
                    or entry.get("field") not in HEADER_FIELDS):
                continue
            key = (str(entry["doc_id"]), str(entry["field"]))
            if key in entries:
                raise ValueError(f"{HEADER_REVIEWS}: {key[0]} {key[1]} has two original_header labels")
            headers = tuple(str(e.get("header") or "") for e in entry.get("evidence") or () if isinstance(e, Mapping))
            entries[key] = {"value": entry.get("value"), "headers": headers}
        _HEADER_CACHE.clear()
        _HEADER_CACHE[digest] = entries
    return _HEADER_CACHE[digest]


def _flat(text: Any) -> str:
    """Case-folded text with periods, commas and every whitespace run collapsed to one space.

    ``Stacy E. Dickson`` and ``Stacy E Dickson`` read the same; both sides are folded alike.
    """
    return re.sub(r"[\s.,]+", " ", str(text)).strip().casefold()


def _header_items(value: Any) -> tuple[str, ...]:
    """A header value as its non-empty flattened items (a recipient list, or one string)."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            pass
    items = value if isinstance(value, (list, tuple)) else ([] if value is None else [value])
    return tuple(flat for flat in (_flat(item) for item in items if item is not None) if flat)


def header_visible(entry: Mapping[str, Any], doc_text: str) -> bool:
    """True when the text shows the header truth: a quoted header line, its value, or the label value.

    Deliberately generous, so only a field the model cannot read is left out: a header line
    (``X-From: Ann M Schmidt``), the part after its colon, or any item of the label value appearing
    anywhere in the text (a quoted reply, a signature) keeps the field scored. Case, whitespace,
    periods and commas are folded (:func:`_flat`). A corpus revision
    that writes the header lines back makes every field visible, so the fix is then a no-op.
    """
    text = _flat(doc_text)
    for header in entry.get("headers") or ():
        line = _flat(header)
        _, sep, rest = line.partition(":")
        if (line and line in text) or (sep and len(rest.strip()) > 3 and rest.strip() in text):
            return True
    return any(item in text for item in _header_items(entry.get("value")))


def drop_unseen_header_truth(doc_type: str, doc_id: Any, expected: Mapping[str, Any] | None,
                             doc_text: str | None) -> tuple[dict[str, Any], list[str]]:
    """SHF-019: ``(expected, dropped)`` without the header truth the document text does not show.

    ``dropped`` is the sorted field names (the row's ``header_unseen``).

    Applies to correspondence only, to the four header fields, and only where the row's truth is
    still the reviewed ``original_header`` value (a near-gold or staged label that replaced it is
    kept). A field whose header line, header value or label value appears in ``doc_text`` stays
    scored (:func:`header_visible`). An empty label is never dropped. A dropped field's
    ``gt_presence`` code becomes ``pending_annotation``, as SHF-015 does. No ``doc_id``, or no or
    empty text, means nothing is checked and nothing is dropped.
    """
    out = dict(expected or {})
    if str(doc_type or "").strip() != "correspondence" or not doc_id or not doc_text:
        return out, []
    reviews = header_reviews()
    dropped: list[str] = []
    for field in HEADER_FIELDS:
        entry = reviews.get((str(doc_id), field))
        if entry is None or field not in out:
            continue
        truth = _header_items(entry.get("value"))
        if not truth or _header_items(out[field]) != truth:
            continue
        if not header_visible(entry, doc_text):
            dropped.append(field)
    if dropped:
        _mark_pending(out, dropped)
    return out, sorted(dropped)


def _mark_pending(out: dict[str, Any], dropped: Iterable[str]) -> None:
    """Drop ``dropped`` from ``out`` and mark them ``pending_annotation`` in its ``gt_presence``."""
    names = list(dropped)
    for name in names:
        out.pop(name, None)
    if "gt_presence" in out:
        original = out["gt_presence"]
        pres = presence_map(out)
        pres.update(dict.fromkeys(names, _975eb8e5fa53a6a477a41ced368030cef37bd2ca13f2c0e8c29e21619973f9c7))
        out["gt_presence"] = json.dumps(pres, sort_keys=True) if isinstance(original, str) else pres


# --- SHF-013: reviewed subclass corrections ----------------------------------------------------

SUBCLASS_CORRECTIONS = "data/labels/review/subclass_corrections.jsonl"
_CORRECTIONS_CACHE: dict[str, dict[str, dict[str, Any]]] = {}


def _pinned_corrections_sha() -> str | None:
    """The sha256 SHF-013's fingerprint pins for the corrections file, or None."""
    target = f"file:{SUBCLASS_CORRECTIONS}"
    for fix in HOTFIXES:
        for name, sha in fix.targets:
            if name == target:
                return sha
    return None


def subclass_corrections() -> dict[str, dict[str, Any]]:
    """``{doc_id: entry}`` of the reviewed subclass corrections whose ``verdict`` is ``correct``.

    ``held`` and ``rejected`` entries are recorded but not applied. Empty when the file is missing
    (SHF-013 is then ``unavailable`` and not applied either). The bytes parsed are the bytes checked:
    the file is read once, its sha256 must equal SHF-013's pinned fingerprint, and the parsed table
    is cached by that hash. A file edited after SHF-013 was validated raises instead of feeding new
    truth to a run that reports the old fingerprint, and so does a file that disappears after
    SHF-013 was validated as current.
    """
    path = data_path(SUBCLASS_CORRECTIONS)
    if path is None or not path.is_file():
        if _STATUS.get("SHF-013") == "current":
            # validated as present, now gone: Hub truth here would disagree with the scores already
            # recorded under SHF-013, so stop rather than score silently without the corrections
            raise RuntimeError(f"{SUBCLASS_CORRECTIONS} disappeared after SHF-013 was validated; restore it")
        return {}
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    pinned = _pinned_corrections_sha()
    if pinned is not None and digest != pinned:
        raise RuntimeError(f"{SUBCLASS_CORRECTIONS} changed since SHF-013 was validated "
                           f"(sha256 {digest[:12]}, pinned {pinned[:12]}); re-review it and update the fingerprint")
    if digest not in _CORRECTIONS_CACHE:
        entries: dict[str, dict[str, Any]] = {}
        for line in raw.decode("utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            if entry.get("verdict") != "correct":
                continue
            if str(entry["doc_id"]) in entries:
                raise ValueError(f"{SUBCLASS_CORRECTIONS}: {entry['doc_id']} is corrected twice")
            entries[str(entry["doc_id"])] = entry
        _CORRECTIONS_CACHE.clear()
        _CORRECTIONS_CACHE[digest] = entries
    return _CORRECTIONS_CACHE[digest]


#: The Hub's derived corporate truth per subclass, ``{subclass: (record_type, intent)}``. On Hub v9.3
#: every one of the 450 corporate rows carries exactly this pair for its subclass, and the production
#: specialist prompt (``corporate_records_specialist_condensed_v1``) teaches the same mapping.
#: ``certificate_of_formation`` has no Hub row, so it has no entry and is never re-derived.
CORPORATE_SUBCLASS_TRUTH: dict[str, tuple[str, str]] = {
    "articles_of_incorporation": ("articles_of_incorporation", "entity_formation"),
    "charter_amendment": ("articles_of_incorporation", "entity_formation"),
    "bylaws": ("bylaws", "governance_rules"),
    "officer_certificate": ("other", "governance_rules"),
    "board_resolution": ("other", "corporate_action_approval"),
    "indenture": ("other", "investor_rights"),
    "rights_instrument": ("rights_instrument", "investor_rights"),
    "powers_of_attorney": ("powers_of_attorney", "authority_delegation"),
    "subsidiary_list": ("other", "other"),
    "other": ("other", "other"),
}
#: The merger subclasses that name the consideration (``merger_consideration`` is the subclass token).
MERGER_CONSIDERATION_SUBCLASSES = frozenset({"all_cash", "all_stock", "mixed_cash_stock", "mixed_cash_stock_election"})


def _token(value: Any) -> str:
    return str(value or "").strip().casefold()


def _derived_moves(cls: str, hub: str, new: str, truth: Mapping[str, Any]) -> dict[str, list[Any]]:
    """SHF-013: ``{field: [hub_value, corrected_value]}`` for one class's derived truth fields."""
    moved: dict[str, list[Any]] = {}
    if cls == "corporate_record":
        before, after = CORPORATE_SUBCLASS_TRUTH.get(hub), CORPORATE_SUBCLASS_TRUTH.get(new)
        pairs = zip(("record_type", "intent"), before, after, strict=True) if before and after else ()
        for field, old, value in pairs:
            if old != value and _token(truth.get(field)) == old:
                moved[field] = [truth.get(field), value]
    elif cls == "contract" and "cuad_family" in truth and _token(truth.get("cuad_family")) == hub:
        moved["cuad_family"] = [truth.get("cuad_family"), new]
    elif cls == "merger_agreement" and new in MERGER_CONSIDERATION_SUBCLASSES \
            and _token(truth.get("merger_consideration")) in ("", hub):
        moved["merger_consideration"] = [truth.get("merger_consideration"), new]
    elif cls == "correspondence" and _token(truth.get("communication_type")) == hub:
        moved["communication_type"] = [truth.get("communication_type"), new]
    return moved


def corrected_derived_truth(doc_class: Any, hub_subclass: Any, corrected: Any,
                            expected: Mapping[str, Any] | None) -> tuple[dict[str, Any], dict[str, list[Any]]]:
    """SHF-013: ``(expected, moved)`` with the subclass-derived truth following a reviewed correction.

    A corrected document keeps the derived fields of its Hub subclass in the truth, so a specialist that
    reads the document right is scored wrong on them. Each derived field moves to the corrected
    subclass's value only while it still holds the Hub subclass's value (an overlay or review that set
    another value is kept):

    - corporate record: ``record_type`` and ``intent``, by :data:`CORPORATE_SUBCLASS_TRUTH`;
    - contract: ``cuad_family``, the canonical subclass token;
    - merger agreement: ``merger_consideration``, the subclass token when it names a consideration
      (also filled when empty, as the label-repaired release does).
    - correspondence: ``communication_type``, the subclass token (the overlay derives it from the Hub
      subclass, so a content-typed correction moves both truths together).

    ``moved`` is ``{field: [hub_value, corrected_value]}``. A filled field is marked ``populated`` in
    ``gt_presence``.
    """
    from mailroom_sandbox.experiment_splits import _subclass_token

    out = dict(expected or {})
    cls = str(doc_class or "")
    hub, new = _subclass_token(cls, hub_subclass), _subclass_token(cls, corrected)
    if not new or hub == new:
        return out, {}
    moved = _derived_moves(cls, hub, new, out)
    for field, (_, value) in moved.items():
        out[field] = value
    if moved and "gt_presence" in out:
        original = out["gt_presence"]
        pres = presence_map(out)
        pres.update(dict.fromkeys(moved, "populated"))
        out["gt_presence"] = json.dumps(pres, sort_keys=True) if isinstance(original, str) else pres
    return out, moved


def corrected_subclass(doc_id: Any, doc_class: Any, hub_subclass: Any) -> str | None:
    """SHF-013: the reviewed subclass that replaces the Hub truth of one document, or None.

    Applied only when the correction names the row's class and the Hub value it was reviewed
    against (canonical tokens), so a Hub relabel or a different class never takes a stale fix.
    """
    from mailroom_sandbox.experiment_splits import _subclass_token

    entry = subclass_corrections().get(str(doc_id or ""))
    if not entry or str(entry.get("doc_class")) != str(doc_class or ""):
        return None
    cls = str(doc_class)
    if _subclass_token(cls, entry.get("hub_subclass")) != _subclass_token(cls, hub_subclass):
        return None
    return str(entry["subclass"])


# --- run-level aggregation helpers ------------------------------------------------------------

def aggregate_extraction(rows: Sequence[Mapping[str, Any] | None]) -> dict[str, Any]:
    """Run-level field F1 (micro over events, and the per-document mean) and hallucination rate."""
    scored = [r for r in rows if r]
    out: dict[str, Any] = {}
    counted = [r for r in scored if all(isinstance(r.get(k), (int, float)) for k in ("tp", "fp", "fn"))]
    if counted:
        tp = sum(int(r["tp"]) for r in counted)
        fp = sum(int(r["fp"]) for r in counted)
        fn = sum(int(r["fn"]) for r in counted)
        out["extraction_tp"], out["extraction_fp"], out["extraction_fn"] = tp, fp, fn
        out["extraction_counts_n"] = len(counted)
        # Contract rows (CUAD headline) carry no event counts, so a micro F1 over the rows that do
        # carry counts would silently cover only some documents. It is reported only when every scored row is counted; the per-document mean
        # (extraction_f1_mean) is the headline otherwise.
        if len(counted) == len(scored):
            p = tp / (tp + fp) if tp + fp else 0.0
            rc = tp / (tp + fn) if tp + fn else 0.0
            out["extraction_f1_micro"] = round(2 * p * rc / (p + rc), 4) if p + rc else 0.0
        else:
            out["extraction_f1_micro"] = None
            out["extraction_f1_micro_reason"] = f"event counts on {len(counted)} of {len(scored)} scored rows"
    f1s = [float(r["extraction_f1"]) for r in scored if isinstance(r.get("extraction_f1"), (int, float))]
    if f1s:
        out["extraction_f1_mean"] = round(sum(f1s) / len(f1s), 4)
        out["extraction_f1_n"] = len(f1s)
    absent = sum(int(r.get("n_documented_absent") or 0) for r in scored)
    if any("n_documented_absent" in r for r in scored):
        hall = sum(int(r.get("n_hallucinated") or 0) for r in scored)
        out["n_documented_absent"], out["n_hallucinated"] = absent, hall
        out["hallucination_rate"] = round(hall / absent, 4) if absent else None
    return out


def raw_rows(rows: Sequence[Mapping[str, Any] | None]) -> list[dict[str, Any] | None]:
    """Each dual row's raw side (its ``raw_dojo`` values over the hotfixed payload)."""
    out: list[dict[str, Any] | None] = []
    for r in rows:
        if not r:
            out.append(None)
            continue
        counts = ("n_documented_absent", "n_hallucinated", "hallucination_rate")
        base = {k: v for k, v in r.items() if k not in counts}
        # A count the raw pass did not produce stays absent (aggregate_extraction keys on presence).
        base.update({k: v for k, v in (r.get("raw_dojo") or {}).items() if not (k in counts and v is None)})
        out.append(base)
    return out


__all__ = [
    "HOTFIXES", "HEADLINE_KEYS", "SUBCLASS_CORRECTIONS", "ScoringHotfix", "aggregate_extraction",
    "captured_event_counts", "corrected_subclass", "current_ids", "currencies", "data_path", "describe", "documented_absent_fields",
    "drop_stale_hub_truth", "dual", "enabled", "hallucination_counts", "headline_basis",
    "subclass_corrections", "hotfixed", "install", "is_active", "merge_dual", "module_sha256",
    "overlay_fields", "raw", "raw_rows", "restore_documented_absences", "revert_truth_overrides",
    "source_sha", "stale", "status", "suite_event_counts",
]
