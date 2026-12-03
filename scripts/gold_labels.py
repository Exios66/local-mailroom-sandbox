#!/usr/bin/env python3
"""Work queue, labeler batches, validation and catalog build for gold labels.

See ``mailroom_sandbox.gold_labels`` for the rules. No model is called here: labels come from
agent sessions that read the batch files and write submission JSONL.

    # the pinned corpus (``ground_truth`` + ``default`` parquet of one revision) in a directory
    python scripts/gold_labels.py queue --corpus data/cache/corpus-ccd040f6 --revision ccd040f6… \
        --out data/runtime/gold/queue.jsonl
    # labeler batches (doc text + target fields), never committed
    python scripts/gold_labels.py batch --queue data/runtime/gold/queue.jsonl --corpus … \
        --doc-class correspondence --size 25 --out data/runtime/gold/batches
    # gate one or more submission files and print a report
    python scripts/gold_labels.py validate --corpus … --submissions data/runtime/gold/sub/*.jsonl
    # build the catalog from label passes, check passes and review decisions; the two passes
    # must be independent (build refuses a file in both roles, a wrong labeler role, a document
    # twice in one pass, a check whose fields are byte-identical to the label's, or two files
    # with the same batch and the same content) and every review decision must match a catalog
    # record. A review line is {"doc_id", "field", "verdict", "reviewer": {"model", "role"}, ...}:
    #   accept        the label stands (near_gold); on a field an --override replaced it must
    #                 also give "value" equal to the current label (a stale accept is refused)
    #   reject        the label is dropped to the supplementary store
    #   correct       "entry": {"value", "evidence"} replaces the label; it must pass the gate
    #   accept_check  adopt the check pass's own entry (value and quotes) for this field; no
    #                 "entry" is written, build takes it from the check submission and gates it.
    #                 The record keeps verdict "accept_check" and value_source.kind "check_pass"
    #                 (a correct verdict gives value_source.kind "review_correction"); the
    #                 overlay records the actual reviewer and review verdict.
    python scripts/gold_labels.py build --corpus … --revision … --label L.jsonl… --check C.jsonl… \
        [--review R.jsonl…] [--override O.jsonl…]
    # apply accept/correct review lines to the committed catalog in place (no label or check
    # passes needed); the correction is gated on the corpus text as in build, and the file joins
    # the manifest's sources.review so the next full build is given it too
    # a line for an already reviewed record must name that review: "supersedes": {"verdict", "value"}
    python scripts/gold_labels.py review --corpus … --review R.jsonl…
    # append passes for documents the catalog does not hold yet, without the earlier source files.
    # Same gates as build (the same functions: roles, independence, the corpus-text gate,
    # reconcile, review resolution); in addition every document needs both a label and a check
    # pass, and it is refused when a document already has a catalog record, when a file name is
    # already in the manifest's sources, or when a review names another document. Existing
    # records are not rewritten; the staged catalog and supplementary store are verified and
    # swapped in together. The added records carry their own --revision in their schema binding;
    # the manifest's binding stays the original build's and each add gets an "additions" entry.
    # add only appends: a later full build must be given every source, the added files too.
    python scripts/gold_labels.py add --corpus … --revision … --label L.jsonl… --check C.jsonl… \
        [--review R.jsonl…]
    # --missing-fields opts into appending only fields the catalog does not hold yet on documents
    # it already holds (for example a target field added to the guide after the build). Every
    # supplied label, check and review key is checked against the catalog first: one collision
    # refuses the whole add. The document's class, hashes and source filename must still match
    # its catalog records; existing records and their bindings are not rewritten.
    python scripts/gold_labels.py add --corpus … --revision … --missing-fields \
        --label L.jsonl… --check C.jsonl… [--review R.jsonl…]
    # integrity of the catalog (or of data/labels/gold-supplementary via --dir), including the
    # near_gold invariant (agreeing check pass, or a review with reviewer model and role)
    python scripts/gold_labels.py check
    # near_gold overlay for Mailroom-Corpus-EDA; refuses a failing catalog and an --out that is a
    # catalog directory or holds some other MANIFEST
    python scripts/gold_labels.py overlay [--out DIR]
"""
from __future__ import annotations

import argparse
import collections
import functools
import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mailroom_sandbox import gold_labels as gl  # noqa: E402
from mailroom_sandbox import text_lineage  # noqa: E402


def _load_corpus(corpus: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    import pandas as pd

    gt = pd.concat([pd.read_parquet(p) for p in sorted(corpus.glob("ground_truth_*.parquet"))])
    docs = pd.concat([pd.read_parquet(p) for p in sorted(corpus.glob("default_*.parquet"))])
    texts = dict(zip(docs["filename"], docs["doc_text"]))
    return apply_subclass_corrections(gt.to_dict("records")), texts


def apply_subclass_corrections(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Label against the reviewed subclass (SHF-013), keeping the Hub's under ``hub_subclass``.

    A corrected document's Hub subclass names the wrong schema, so its salient fields, and the
    check that a label belongs to the document's schema, follow the reviewed correction, as
    production truth does. Catalog records written before a correction carry the Hub value, so the
    identity checks accept either.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    if not sh.enabled("SHF-013"):
        raise SystemExit("gold_labels refused: SHF-013 (reviewed subclass) is not current; run "
                         "scripts/check_hotfixes.py. Labels follow the reviewed subclass schema.")
    for row in rows:
        fixed = sh.corrected_subclass(row.get("document_id"), row.get("expected"), row.get("expected_subclass"))
        if fixed:
            row["hub_subclass"] = row.get("expected_subclass")
            row["expected_subclass"] = fixed
    return rows


def _subclass_names(subclass: Any, hub_subclass: Any) -> set[Any]:
    """The subclass a document's catalog records may carry: the reviewed one, or the Hub's before it."""
    return {v for v in (subclass, hub_subclass) if v is not None}


def _rows_by_doc(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["document_id"]: r for r in rows}


def cmd_queue(args: argparse.Namespace) -> int:
    rows, _ = _load_corpus(Path(args.corpus))
    queue = gl.work_queue(rows, tiers=args.tiers)
    for q in queue:
        q["revision"] = args.revision
    gl.write_jsonl(Path(args.out), queue)
    counts = collections.Counter()
    for q in queue:
        for f in q["fields"]:
            counts[(q["doc_class"], f)] += 1
    print(f"{len(queue)} documents queued")
    for (cls, f), n in sorted(counts.items()):
        print(f"  {cls:18} {f:26} {n}")
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    queue = [q for q in gl.read_jsonl(Path(args.queue)) if q["doc_class"] == args.doc_class]
    done = set()
    for path in args.skip or []:
        done |= {s["doc_id"] for s in gl.read_jsonl(Path(path))}
    queue = [q for q in queue if q["doc_id"] not in done]
    rows, texts = _load_corpus(Path(args.corpus))
    if args.max_chars:
        queue = [q for q in queue if len(texts.get(q["filename"], "")) <= args.max_chars]
    by_doc = _rows_by_doc(rows) if args.cuad_pointers else {}
    pointed = collections.Counter()
    queue.sort(key=lambda q: (len(texts.get(q["filename"], "")), q["doc_id"]))
    if args.limit:
        queue = queue[: args.limit]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    chunks, cur, cur_chars = [], [], 0
    for q in queue:
        size = len(texts[q["filename"]])
        if cur and (len(cur) >= args.size or (args.max_batch_chars and cur_chars + size > args.max_batch_chars)):
            chunks.append(cur)
            cur, cur_chars = [], 0
        cur.append(q)
        cur_chars += size
    if cur:
        chunks.append(cur)
    for i, chunk in enumerate(chunks):
        bdir = out / f"{args.doc_class}-{i:03d}"
        bdir.mkdir(parents=True, exist_ok=True)
        entries = []
        for q in chunk:
            text = texts[q["filename"]]
            (bdir / f"{q['doc_id']}.txt").write_text(text, encoding="utf-8")
            entry = {**q, "text_file": f"{q['doc_id']}.txt", "chars": len(text)}
            if args.cuad_pointers:
                pointers = gl.cuad_pointers(by_doc.get(q["doc_id"], {}), q["fields"], text)
                if pointers:
                    entry["pointers"] = pointers
                    pointed["documents"] += 1
                    pointed["fields"] += len(pointers)
            entries.append(entry)
        gl.write_jsonl(bdir / "batch.jsonl", entries)
        n += 1
    print(f"{len(queue)} documents in {n} batches under {out}")
    if args.cuad_pointers:
        print(f"CUAD pointers on {pointed['fields']} fields of {pointed['documents']} documents "
              "(label passes only; build check batches without --cuad-pointers)")
    return 0


def _validate_all(corpus: Path, paths: list[str]) -> list[tuple[dict, dict, gl.SubmissionResult, str]]:
    rows, texts = _load_corpus(corpus)
    by_doc = _rows_by_doc(rows)
    out = []
    for path in paths:
        for sub in gl.read_jsonl(Path(path)):
            row = by_doc.get(sub.get("doc_id"))
            if row is None:
                print(f"unknown doc_id {sub.get('doc_id')!r} in {path}", file=sys.stderr)
                continue
            text = texts[row["filename"]]
            measured = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if row.get("content_sha256") and row["content_sha256"] != measured:
                raise SystemExit(f"{sub.get('doc_id')}: corpus text does not match its content_sha256; "
                                 "refusing to label a document whose text is not the published one")
            if row["expected"] in ("corporate_record", "merger_agreement"):
                try:
                    (gl._corporate_subclass if row["expected"] == "corporate_record" else gl._merger_subclass)(row.get("expected_subclass"))
                except KeyError as exc:
                    raise SystemExit(f"{sub.get('doc_id')}: {exc}") from exc
            doc = {"doc_id": row["document_id"], "filename": row["filename"], "doc_class": row["expected"],
                   "subclass": row.get("expected_subclass"), "content_sha256": measured}
            if row.get("hub_subclass") is not None:
                doc["hub_subclass"] = row["hub_subclass"]
            out.append((doc, sub, gl.validate_submission(sub, text, row["expected"], doc["subclass"]), text))
    return out


#: Convention flags: label mistakes the gate's token check lets through, one per pattern in the
#: mislabel catalogue (``reports/labels/mislabel-catalogue.md``). ``validate`` prints them for
#: bare-bones fields only; a pass resolves each one or explains it in ``supplementary.notes``. They
#: do not reject a field.
CONVENTION_VOCAB: dict[tuple[str, str], frozenset[str]] = {
    ("corporate_record", "instrument_kind"): frozenset(
        {"warrant", "rights plan", "preferred stock", "registration rights", "specimen stock"}),
}
_ROLE_SUFFIX = re.compile(r",\s+as\s+[A-Z][\w.&'-]*(?:(?:\s+|,\s*|\s+and\s+)[A-Z][\w.&'-]*)*\s*$")
_NOT_PARTY_SIGNER = re.compile(r"\b(witness(?:es|ed)?|attest(?:ed)?|notary|guarant(?:y|ee|or)|joinder|"
                               r"acknowledg(?:e)?ment)\b", re.IGNORECASE)
#: Only the salutations a committed record settles as a null recipient: the labeling guide's
#: recipient row ("Dear Friends", "Gentlemen", "All", "To Our Readers";
#: docs/gold-labels/LABELING_GUIDE.md) and the ``group`` policy vote ("All Interested Parties";
#: data/labels/review/policy_questions.json and consensus_votes.jsonl). A leading "Dear" is ignored.
#: A header's group or list name is the first To entry and is not flagged.
_GENERIC_ADDRESSEES = frozenset({"friends", "gentlemen", "all", "to our readers", "all interested parties"})


CORE_FIELDS = Path(__file__).resolve().parents[1] / "config" / "extraction" / "core_fields_v1.json"


@functools.lru_cache(maxsize=1)
def _core_classes() -> dict[str, Any]:
    return json.loads(CORE_FIELDS.read_text(encoding="utf-8")).get("classes", {})


def bare_bones_fields(doc_class: str, subclass: str | None = None) -> frozenset[str]:
    """The labeling targets in ``config/extraction/core_fields_v1.json``: class core plus the
    subclass add-on, minus its exclusions (every subclass's add-on when the subclass is unknown)."""
    spec = _core_classes().get(doc_class, {})
    subs = spec.get("subclasses", {})
    fields = set(spec.get("core", {}))
    for sub in ([subs[subclass]] if subclass in subs else list(subs.values())):
        fields |= set(sub.get("add", {}))
    if subclass in subs:
        fields -= set(subs[subclass].get("exclude", []))
    return frozenset(fields)


def _fold(value: Any) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(value).casefold()).split())


def convention_problems(doc_class: str, fields: Any, subclass: str | None = None) -> list[tuple[str, str, str]]:
    """(field, check, why) for each convention a submission's populated bare-bones values break.

    Only bare-bones fields (``bare_bones_fields``) are checked: other fields are not labeling targets.
    """
    out: list[tuple[str, str, str]] = []
    if not isinstance(fields, Mapping):
        return out
    targets = bare_bones_fields(doc_class, subclass)
    for name, entry in sorted(fields.items()):
        if name not in targets or not isinstance(entry, Mapping) or entry.get("value") in (None, "", []):
            continue
        value = entry["value"]
        items = [str(v) for v in value] if isinstance(value, list) else [str(value)]
        quotes = [str(q) for q in entry.get("evidence") or []]
        vocab = CONVENTION_VOCAB.get((doc_class, name))
        if vocab is not None and any(i.strip().lower() not in vocab for i in items):
            out.append((name, "closed_vocabulary", "use one of: " + ", ".join(sorted(vocab))))
        if name == "parties" and doc_class in ("contract", "merger_agreement") and any(
                _ROLE_SUFFIX.search(i) for i in items):
            out.append((name, "party_role_words", "the legal name only: drop the ', as <role>' words"))
        if name == "signatories" and doc_class in ("contract", "merger_agreement") and any(
                _NOT_PARTY_SIGNER.search(q) for q in quotes):
            out.append((name, "signatory_not_party_signer",
                        "a witness, attester, notary or an appended guaranty, joinder or acknowledgment "
                        "signer is not a signatory: keep only people who sign the agreement itself"))
        if isinstance(value, list):
            folded = [_fold(i) for i in items]
            if len(set(folded)) < len(folded):
                out.append((name, "list_repeats", "each distinct item once"))
        if name == "recipient" and doc_class == "correspondence" and any(
                _fold(i).removeprefix("dear ") in _GENERIC_ADDRESSEES for i in items):
            out.append((name, "generic_addressee",
                        "a generic salutation is not a recipient: use the named addressee or leave it absent; "
                        "a header's first To entry stands, explained in supplementary.notes"))
    return out


def cmd_validate(args: argparse.Namespace) -> int:
    results = _validate_all(Path(args.corpus), args.submissions)
    ok = collections.Counter()
    bad = collections.Counter()
    reasons = collections.Counter()
    flags = collections.Counter()
    for doc, sub, _res, _text in results:
        for name, check, why in convention_problems(doc["doc_class"], sub.get("fields"), doc.get("subclass")):
            flags[(name, check)] += 1
            print(f"  CONVENTION {doc['doc_id']}.{name}: {check}: {why}")
    for doc, _sub, res, _text in results:
        for name, fr in res.fields.items():
            key = (doc["doc_class"], name)
            if fr.ok:
                ok[key] += 1
            else:
                bad[key] += 1
                reasons[(name, (fr.reason or "")[:60])] += 1
                if args.verbose:
                    print(f"  REJECT {doc['doc_id']}.{name}: {fr.reason} (value={fr.value!r})")
        if not res.payload_valid:
            print(f"  SCHEMA {doc['doc_id']}: {res.payload_error}")
    print(f"{len(results)} submissions")
    for key in sorted(set(ok) | set(bad)):
        total = ok[key] + bad[key]
        print(f"  {key[0]:18} {key[1]:26} pass {ok[key]}/{total}")
    if reasons:
        print("rejections:")
        for (name, why), n in reasons.most_common(20):
            print(f"  {n:4}  {name}: {why}")
    if flags:
        print("convention flags (resolve, or explain in supplementary.notes):")
        for (name, check), n in sorted(flags.items()):
            print(f"  {n:4}  {name}: {check}")
    return 0


def _schema_binding(revision: str) -> dict[str, Any]:
    gl._ensure_vendor_path()
    from schemas import documents

    import llm_dojo_scoring
    from llm_dojo_scoring.schemas.corporate_record_schema import SUBCLASS_SCHEMAS, corporate_record_json_schema

    def _vendor_commit(name: str) -> str | None:
        text = (gl.repo_root() / "vendor" / name / "VENDOR.md").read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.startswith("- Exact source commit:"):
                return line.split("`")[1]
        return None

    schema_json = {k: v.model_json_schema() for k, v in documents.EXTRACTION_SCHEMAS.items()}
    corporate_json = {s: corporate_record_json_schema(s) for s in SUBCLASS_SCHEMAS}
    return {
        "dataset": "Lucius-Morningstar/mailroom-dataset",
        "dataset_revision": revision,
        "mailroom_commit": _vendor_commit("llm-mailroom"),
        "dojo_commit": _vendor_commit("llm-dojo-scoring"),
        "dojo_version": getattr(llm_dojo_scoring, "__version__", None),
        "extraction_schemas_sha256": hashlib.sha256(
            json.dumps(schema_json, sort_keys=True).encode("utf-8")).hexdigest(),
        "corporate_subclass_schemas_sha256": hashlib.sha256(
            json.dumps(corporate_json, sort_keys=True).encode("utf-8")).hexdigest(),
    }


def _pass_problems(args: argparse.Namespace) -> list[str]:
    """Why these inputs cannot make independent passes (empty = fine).

    ``near_gold`` from agreement means two independent agent passes; a file in both roles, a
    submission that says it is the other pass, or one document twice in a pass would let a
    single reading agree with itself. (The same model family may write both passes.)
    """
    problems = []
    label_files, check_files = list(args.label), list(args.check or [])
    override_files = list(args.override or [])
    both = {str(Path(p).resolve()) for p in label_files} & {str(Path(p).resolve()) for p in check_files}
    problems += [f"{p}: given to both --label and --check" for p in sorted(both)]
    for kind, role, files in (("label", "label", label_files), ("check", "check", check_files),
                              ("override", "label", override_files)):
        seen: dict[str, str] = {}
        for path in files:
            for sub in gl.read_jsonl(Path(path)):
                doc_id = sub.get("doc_id")
                labeler = sub.get("labeler")
                got = labeler.get("role") if isinstance(labeler, dict) else None
                if got != role:
                    problems.append(f"{path}: {doc_id}: labeler role is {got!r}, a --{kind} submission needs {role!r}")
                if doc_id in seen:
                    problems.append(f"{path}: {doc_id} appears twice in the --{kind} files (also in {seen[doc_id]})")
                seen[doc_id] = path
    problems += _independence_problems(label_files, check_files)
    return problems


def _file_sha(path: str, cache: dict[str, str]) -> str:
    if path not in cache:
        cache[path] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return cache[path]


def _independence_problems(label_files: list[str], check_files: list[str]) -> list[str]:
    """A check that is a copy of its label is not a second reading: byte-identical fields for a
    document, or label and check labelers with one batch id out of files with identical content."""
    labels = {}
    for path in label_files:
        for sub in gl.read_jsonl(Path(path)):
            labels.setdefault(sub.get("doc_id"), (path, sub))
    hashes: dict[str, str] = {}
    problems = []
    for path in check_files:
        for chk in gl.read_jsonl(Path(path)):
            doc_id = chk.get("doc_id")
            if doc_id not in labels:
                continue
            lpath, lab = labels[doc_id]
            fields = chk.get("fields")
            if fields and json.dumps(fields, sort_keys=True) == json.dumps(lab.get("fields"), sort_keys=True):
                problems.append(f"{path}: {doc_id}: check fields are identical to the label pass in {lpath}; "
                                "not an independent pass")
            lb, cb = (s.get("labeler") for s in (lab, chk))
            lbatch = lb.get("batch") if isinstance(lb, dict) else None
            cbatch = cb.get("batch") if isinstance(cb, dict) else None
            if lbatch and lbatch == cbatch and _file_sha(lpath, hashes) == _file_sha(path, hashes):
                problems.append(f"{path}: {doc_id}: label and check carry batch {lbatch!r} out of files "
                                f"with the same content ({lpath}); not an independent pass")
    return problems


class _BuildError(Exception):
    """A build step that stops the run; the message goes to stderr, exit code 1."""


def _review_line_problems(where: str, r: dict) -> list[str]:
    """Why one review line is unusable (reviewer, then verdict)."""
    problems = []
    why = gl.reviewer_problem(r.get("reviewer"))
    if why:
        problems.append(f"{where} {why}" if why == "has no reviewer" else f"{where}: {why}")
    verdict = r.get("verdict")
    if verdict is None:
        problems.append(f"{where} has no verdict")
    elif verdict not in gl.REVIEW_VERDICTS:
        problems.append(f"{where}: unknown verdict {verdict!r}")
    elif verdict == "correct" and not isinstance(r.get("entry"), dict):
        problems.append(f"{where}: verdict 'correct' needs an entry")
    return problems


def _load_reviews(paths: list[str], problems: list[str]) -> dict[tuple[str, str], dict]:
    """Read the review files into {(doc_id, field): decision}; append what is wrong to ``problems``."""
    reviews: dict[tuple[str, str], dict] = {}
    for path in paths:
        for n, r in enumerate(gl.read_jsonl(Path(path)), start=1):
            if not isinstance(r, dict) or not isinstance(r.get("doc_id"), str) or not isinstance(r.get("field"), str):
                problems.append(f"{path}: line {n}: a review needs a doc_id and a field")
                continue
            where = f"{path}: review of {r['doc_id']}.{r['field']}"
            problems += _review_line_problems(where, r)
            key = (r["doc_id"], r["field"])
            if key in reviews:
                # A line that names the review it replaces ("supersedes") wins over that review.
                if "supersedes" in r and "supersedes" not in reviews[key]:
                    reviews[key] = r
                elif "supersedes" in reviews[key] and "supersedes" not in r:
                    pass
                else:
                    problems.append(f"{where}: duplicate review for {r['doc_id']}.{r['field']} (in {path})")
                continue
            reviews[key] = r
    return reviews


def _merge_overrides(corpus: Path, args: argparse.Namespace, labels: list) -> list:
    """Apply the relabel pass (--override) to the label passes.

    A relabel pass replaces the named fields of earlier label passes, for example after a guide
    rule changed. Its fields are catalogued with its own labeler and are not reconciled against
    an earlier check pass. Only a field that passes the gate replaces the earlier label; a
    failing one leaves it in place (its reject is kept).
    """
    overrides = _validate_all(corpus, args.override or [])
    replaced = {(d["doc_id"], f) for d, _, res, _ in overrides for f, fr in res.fields.items() if fr.ok}
    for doc, sub, res, _ in labels:
        for name in [f for f in res.fields if (doc["doc_id"], f) in replaced]:
            del res.fields[name]
    return labels + [(d, {**sub, "relabel": True}, r, t) for d, sub, r, t in overrides]


def _resolve_decision(rec: dict, decision: dict, chk: Any, doc: dict, text: str, *,
                      relabel: bool = False) -> dict:
    """Turn a review line into the fields ``gl.apply_review`` takes (raises _BuildError)."""
    if decision["verdict"] == "accept" and (relabel or "value" in decision):
        # An accept is keyed by doc and field only: on a relabelled field (or whenever the line
        # names a value) it must name the value it reviewed, so a stale accept of the replaced
        # label never promotes the new one.
        if "value" not in decision or decision["value"] != rec.get("value"):
            raise _BuildError(f"accept for {rec['doc_id']}.{rec['field']} does not name the current "
                              f"value {rec.get('value')!r}; re-review it")
    if decision["verdict"] == "accept_check":
        # The reviewer adopts the check pass's answer, quotes and all; the record
        # keeps the verdict and names the check labeler as the value's source.
        entry = ((chk[0].get("fields") or {}).get(rec["field"]) if chk else None)
        if entry is None:
            raise _BuildError(f"accept_check for {rec['doc_id']}.{rec['field']}: no check answer")
        decision = {**decision, "entry": entry, "check_labeler": chk[0].get("labeler")}
    if decision["verdict"] in ("correct", "accept_check"):
        fixed = gl.validate_submission(
            {"doc_id": doc["doc_id"], "fields": {rec["field"]: decision["entry"]}}, text,
            doc["doc_class"], doc.get("subclass"))
        fr = fixed.fields[rec["field"]]
        if not fr.ok:
            raise _BuildError(f"review correction for {rec['doc_id']}.{rec['field']} fails the gate: "
                              f"{fr.reason}")
        decision = {**decision, "value": fr.value, "evidence": fr.evidence,
                    "presence": fr.presence, "absent_reason": fr.absent_reason}
    return {k: v for k, v in decision.items() if k not in ("doc_id", "field", "entry")}


def _build_rows(labels: list, checks: dict, reviews: dict[tuple[str, str], dict], binding: dict[str, Any]
                ) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Reconcile every label with its check pass and review into catalog and supplementary rows."""
    applied: set[tuple[str, str]] = set()
    catalog: dict[str, list[dict]] = collections.defaultdict(list)
    supplementary: dict[str, list[dict]] = collections.defaultdict(list)
    for doc, sub, res, text in labels:
        chk = None if sub.get("relabel") else checks.get(doc["doc_id"])
        records, rejects = gl.reconcile(doc, text, res, chk[1] if chk else None, sub.get("labeler", {}),
                                        chk[0].get("labeler", {}) if chk else None, binding)
        for rec in records:
            decision = reviews.get((rec["doc_id"], rec["field"]))
            if decision is not None:
                applied.add((rec["doc_id"], rec["field"]))
                rec = gl.apply_review(rec, _resolve_decision(rec, decision, chk, doc, text,
                                                                relabel=bool(sub.get("relabel"))))
            if rec["status"] == "rejected":
                supplementary[doc["doc_class"]].append({"kind": "review_rejected", **rec})
            else:
                catalog[doc["doc_class"]].append(rec)
        for rej in rejects:
            supplementary[doc["doc_class"]].append({"kind": "gate_reject", **rej})
        extra = {"label": sub.get("supplementary")}
        if chk:
            extra["check"] = chk[0].get("supplementary")
        if any(v for v in extra.values()):
            supplementary[doc["doc_class"]].append({"kind": "notes", "doc_id": doc["doc_id"], **extra})

    orphans = sorted(set(reviews) - applied)
    if orphans:
        raise _BuildError("build refused: review decisions match no catalog record:\n  "
                          + "\n  ".join(f"{d}.{f}" for d, f in orphans))
    return catalog, supplementary


def _class_counts(data: dict[str, list[dict]]) -> dict[str, Any]:
    counts: dict[str, Any] = {}
    for cls, recs in data.items():
        c: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        for r in recs:
            c[r.get("field", "-")][r.get("status") or r.get("kind")] += 1
        counts[cls] = {f: dict(v) for f, v in sorted(c.items())}
    return counts


def _one_writer(cmd):
    """Run a store-writing command (``build``, ``add``, ``review``) as the only writer.

    Each one reads the stores, stages their new contents and swaps them in. Two writers that read
    the same catalog would each stage only their own batch, and the later swap would erase the
    earlier batch while both reported success. A second writer is refused (exit 1, nothing
    written) rather than queued, so it re-reads the stores when it is run again.
    """
    @functools.wraps(cmd)
    def locked(args: argparse.Namespace) -> int:
        import fcntl

        lock = gl.gold_dir().parent / ".gold-labels.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a") as guard:
            try:
                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(f"{cmd.__name__.removeprefix('cmd_')} refused: another gold_labels build, add or review "
                      f"holds {lock}; nothing was written. Run it again once that one has finished.",
                      file=sys.stderr)
                return 1
            return cmd(args)  # closing the descriptor drops the lock
    return locked


@contextmanager
def _staging(directory: Path):
    """A temporary directory beside ``directory`` (same filesystem, so files move atomically)."""
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=f".{directory.name}-stage-") as tmp:
        yield Path(tmp)


def _snapshot(directory: Path) -> dict[str, bytes]:
    """The bytes of ``directory``'s jsonl files and MANIFEST, for ``_restore``."""
    owned = [*directory.glob("*.jsonl"), directory / "MANIFEST.json"] if directory.exists() else []
    return {p.name: p.read_bytes() for p in owned if p.exists()}


def _restore(directory: Path, snapshot: dict[str, bytes]) -> None:
    """Put ``directory``'s jsonl files and MANIFEST back as ``snapshot`` had them."""
    directory.mkdir(parents=True, exist_ok=True)
    for path in [*directory.glob("*.jsonl"), directory / "MANIFEST.json"]:
        if path.name not in snapshot and path.exists():
            path.unlink()
    for name, blob in snapshot.items():
        (directory / name).write_bytes(blob)


def _swap_in(stage: Path, directory: Path) -> None:
    """Replace ``directory``'s jsonl files and MANIFEST with the staged ones; restore them on failure."""
    previous = _snapshot(directory)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        for stale in directory.glob("*.jsonl"):
            stale.unlink()
        for staged in sorted(stage.iterdir()):
            os.replace(staged, directory / staged.name)
    except BaseException:
        _restore(directory, previous)
        raise


def _swap_in_both(gold_stage: Path, gold: Path, supp_stage: Path, supp: Path) -> None:
    """Replace the catalog and the supplementary store with their staged copies, together or not at all."""
    before = _snapshot(gold)
    _swap_in(gold_stage, gold)
    try:
        _swap_in(supp_stage, supp)
    except BaseException:  # the stores change together or not at all
        _restore(gold, before)
        raise


def _write_class_files(directory: Path, data: dict[str, list[dict]]) -> dict[str, str]:
    """Write one sorted ``<class>.jsonl`` per class into ``directory``; return {file name: sha256}."""
    files = {}
    for cls, recs in sorted(data.items()):
        recs.sort(key=lambda r: (r.get("doc_id", ""), r.get("field", ""), r.get("kind", "")))
        files[f"{cls}.jsonl"] = gl.write_jsonl(directory / f"{cls}.jsonl", recs)
    return files


def _write_catalog_dir(directory: Path, data: dict[str, list[dict]], schema: str, now: str,
                       binding: dict[str, Any], args: argparse.Namespace) -> None:
    """Replace one catalog directory's jsonl files and MANIFEST."""
    directory.mkdir(parents=True, exist_ok=True)
    for stale in directory.glob("*.jsonl"):
        stale.unlink()
    files = _write_class_files(directory, data)
    manifest = {
        "schema": schema,
        "built_at": now,
        "builder": "scripts/gold_labels.py build",
        "binding": binding,
        "target_fields": gl.TARGET_FIELDS,
        "truth_statuses": list(gl.TRUTH_STATUSES) if schema == gl.SCHEMA else [],
        "sources": {"label": sorted(Path(p).name for p in args.label),
                    "check": sorted(Path(p).name for p in args.check or []),
                    "review": sorted(Path(p).name for p in args.review or []),
                    "override": sorted(Path(p).name for p in args.override or [])},
        "counts": _class_counts(data),
        "files": files,
    }
    if schema == gl.SUPPLEMENTARY_SCHEMA:
        manifest["note"] = "Supplementary labeler output. Never ground truth; no scorer reads it."
    (directory / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8")


@_one_writer
def cmd_build(args: argparse.Namespace) -> int:
    corpus = Path(args.corpus)
    missing = [p for p in [*args.label, *(args.check or []), *(args.review or []), *(args.override or [])]
               if not Path(p).is_file()]
    if missing:
        print("build refused: input files not found:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1
    problems = _pass_problems(args)
    reviews = _load_reviews(args.review or [], problems)
    if problems:
        print("build refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    labels = _merge_overrides(corpus, args, _validate_all(corpus, args.label))
    checks = {(d["doc_id"]): (sub, res) for d, sub, res, _ in _validate_all(corpus, args.check or [])}
    binding = _schema_binding(args.revision)
    try:
        catalog, supplementary = _build_rows(labels, checks, reviews, binding)
    except _BuildError as exc:
        print(exc, file=sys.stderr)
        return 1

    gold, supp = gl.gold_dir(), gl.supplementary_dir()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Build both stores beside their directories and verify the catalog there; nothing is
    # replaced unless it passes (a near_gold value the Dojo cannot parse is refused before writing).
    with _staging(gold) as gold_stage, _staging(supp) as supp_stage:
        _write_catalog_dir(gold_stage, catalog, gl.SCHEMA, now, binding, args)
        left = gl.verify_catalog(gold_stage)
        if left:
            print("build refused: the built catalog fails its check; nothing was written:\n  "
                  + "\n  ".join(left), file=sys.stderr)
            return 1
        _write_catalog_dir(supp_stage, supplementary, gl.SUPPLEMENTARY_SCHEMA, now, binding, args)
        _swap_in_both(gold_stage, gold, supp_stage, supp)
    print(f"catalog: {sum(len(v) for v in catalog.values())} labels; "
          f"supplementary: {sum(len(v) for v in supplementary.values())} rows")
    print(f"MANIFEST sha256 {gl.manifest_sha(gold)}")
    return 0


def _pass_doc_ids(paths: list[str]) -> set[str]:
    return {str(sub.get("doc_id")) for path in paths for sub in gl.read_jsonl(Path(path))}


def _settles(review: Mapping[str, Any] | None, entry: Any) -> bool:
    """A correct settles a field; an accept settles it only when it names the label's own value."""
    review = review or {}
    if review.get("verdict") == "correct":
        return True
    return (review.get("verdict") == "accept" and isinstance(entry, Mapping) and "value" in review
            and review["value"] == entry.get("value"))


def _review_settled_docs(label_paths: list[str], reviews: dict[tuple[str, str], dict]) -> set[str]:
    """Documents whose label pass has fields and a settling review for each: a correct, or an
    accept that names the labelled value (an accept of no value, or of another one, is no second
    reading of this label)."""
    settled = set()
    for path in label_paths:
        for sub in gl.read_jsonl(Path(path)):
            fields = sub.get("fields")
            if isinstance(fields, Mapping) and fields and all(
                    _settles(reviews.get((sub.get("doc_id"), f)), entry) for f, entry in fields.items()):
                settled.add(str(sub.get("doc_id")))
    return settled


def _add_input_problems(args: argparse.Namespace, reviews: dict[tuple[str, str], dict]) -> list[str]:
    """What is wrong with the given passes before the committed catalog is looked at."""
    problems = _pass_problems(args)
    names = collections.Counter(Path(p).name for p in [*args.label, *args.check, *(args.review or [])])
    problems += [f"{name}: given twice (a file's name is its source id in the manifest)"
                 for name, n in sorted(names.items()) if n > 1]
    labelled, checked = _pass_doc_ids(args.label), _pass_doc_ids(args.check)
    # A document left without its check pass would stay a lone candidate for good: add refuses a
    # document that already has a catalog record, so the check could never be added later. The
    # exception is a document whose every labelled field a review settles (a correct, or an accept
    # naming the labelled value): the reviewer's source reading is then the second reading, as
    # near_gold allows. This is the
    # way to admit a document whose check was a copy of its label: withhold the copy, review.
    settled = _review_settled_docs(args.label, reviews)
    problems += [f"{d}: has no check pass (a document is added with both passes, or with a review "
                 "that settles every labelled field: a correct, or an accept naming the labelled value)" for d in sorted(labelled - checked - settled)]
    problems += [f"{d}: has a check pass but no label pass" for d in sorted(checked - labelled)]
    return problems


def _load_store(directory: Path, schema: str, what: str) -> tuple[dict[str, Any], dict[str, list[dict]]]:
    """A committed store's manifest and its rows by class (raises _BuildError if it is not one)."""
    manifest_path = directory / "MANIFEST.json"
    if not manifest_path.is_file():
        raise _BuildError(f"add refused: no {what} to add to ({manifest_path} is missing); run build first")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != schema:
        raise _BuildError(f"add refused: {manifest_path} has schema {manifest.get('schema')!r}, not {schema!r}")
    return manifest, {Path(name).stem: gl.read_jsonl(directory / name) for name in sorted(manifest.get("files", {}))}


def _rewrite_drift(stage: Path, manifest: dict[str, Any], data: dict[str, list[dict]]) -> list[str]:
    """Files whose rows would not be written back byte for byte (an add must not rewrite a record)."""
    files = _write_class_files(stage, {cls: list(recs) for cls, recs in data.items()})
    for path in stage.glob("*.jsonl"):
        path.unlink()
    return [f"{name}: re-serialising its rows changes the file; add would rewrite existing records"
            for name, sha in sorted(files.items()) if manifest["files"].get(name) != sha]


def _added_manifest(old: dict[str, Any], data: dict[str, list[dict]], files: dict[str, str],
                    args: argparse.Namespace, binding: dict[str, Any], now: str, doc_ids: list[str],
                    *, missing_fields: bool = False) -> dict[str, Any]:
    """``old`` with the new files, counts and sources, and one ``additions`` entry.

    ``binding`` and ``built_at`` stay the original build's: they describe the records already
    there. The added records carry their own schema binding (and ``additions[].binding`` repeats it).
    ``target_fields`` is refreshed to the guide's current list so a field supported after the build
    is recorded; no existing record or binding is rewritten. A ``--missing-fields`` add is marked
    in its ``additions`` entry.
    """
    given = {"label": sorted(Path(p).name for p in args.label),
             "check": sorted(Path(p).name for p in args.check),
             "review": sorted(Path(p).name for p in args.review or [])}
    sources = {role: list(names) for role, names in old.get("sources", {}).items()}
    for role, names in given.items():
        sources[role] = sorted({*sources.get(role, []), *names})
    entry = {"added_at": now, "builder": "scripts/gold_labels.py add", "binding": binding,
             "documents": doc_ids, "sources": given}
    if missing_fields:
        entry["missing_fields"] = True
    return {**old, "files": files, "counts": _class_counts(data), "sources": sources, "added_at": now,
            "target_fields": gl.TARGET_FIELDS, "additions": [*old.get("additions", []), entry]}


def _pass_keys(paths: list[str]) -> set[tuple[str, str]]:
    """Every ``(doc_id, field)`` a label/check pass supplies, including a field the gate rejects."""
    keys: set[tuple[str, str]] = set()
    for path in paths:
        for sub in gl.read_jsonl(Path(path)):
            fields = sub.get("fields")
            if isinstance(fields, Mapping):
                keys |= {(str(sub.get("doc_id")), str(name)) for name in fields}
    return keys


def _add_problems(args: argparse.Namespace, reviews: dict[tuple[str, str], dict], gdata: dict[str, list[dict]],
                  manifests: list[dict[str, Any]], *, missing_fields: bool = False) -> list[str]:
    """Documents, fields and file names the committed catalog already holds."""
    held = {r["doc_id"] for recs in gdata.values() for r in recs}
    supplied_docs = _pass_doc_ids(args.label) | _pass_doc_ids(args.check)
    if missing_fields:
        held_keys = {(r["doc_id"], r["field"]) for recs in gdata.values() for r in recs}
        supplied_keys = _pass_keys([*args.label, *args.check]) | set(reviews)
        problems = [f"{d}: not in the catalog (add new documents without --missing-fields)"
                    for d in sorted(supplied_docs - held)]
        problems += [f"{d}.{f}: already has a catalog record (settle it with `review`; "
                     "--missing-fields adds only new fields)"
                     for d, f in sorted(supplied_keys & held_keys)]
    else:
        given = {*supplied_docs, *(d for d, _ in reviews)}
        problems = [f"{d}: already has a catalog record (settle it with `review`, or rebuild with every source)"
                    for d in sorted(given & held)]
    taken = {n for m in manifests for names in m.get("sources", {}).values() for n in names}
    problems += [f"{Path(p).name}: already a source of the catalog (rename the new file)"
                 for p in [*args.label, *args.check, *(args.review or [])] if Path(p).name in taken]
    return problems


def _missing_field_source_problems(labelled: list, checked: list,
                                   gdata: dict[str, list[dict]]) -> list[str]:
    """Why an existing document's source identity differs from its catalog records (empty = fine).

    A missing-field add writes new rows under a ``doc_id`` whose records the catalog already
    holds, so the text, document class and source filename must be the ones those records were
    built from. Comparing every existing record keeps a catalog whose own rows disagree from
    admitting a revision or another class under the same id.
    """
    docs = {doc["doc_id"]: (doc, text) for doc, _sub, _res, text in [*labelled, *checked]}
    problems = []
    for doc, sub, res, _text in [*labelled, *checked]:
        if res.payload_error and not res.fields:
            problems.append(f"{doc['doc_id']}: {res.payload_error}")
        elif isinstance(sub.get("fields"), Mapping) and not sub["fields"]:
            problems.append(f"{doc['doc_id']}: submission has no fields to add")
    if problems:
        return problems
    held: dict[str, list[dict]] = collections.defaultdict(list)
    for recs in gdata.values():
        for rec in recs:
            held[rec["doc_id"]].append(rec)
    for doc_id in sorted(set(docs) & set(held)):
        doc, text = docs[doc_id]
        identities = {(r.get("doc_class"), r.get("content_sha256"), r.get("doc_sha"), r.get("filename"))
                      for r in held[doc_id]}
        if len(identities) != 1:
            problems.append(f"{doc_id}: its catalog records disagree on the source identity; "
                            "rebuild the catalog before adding fields")
            continue
        cls, content_sha, doc_sha, filename = next(iter(identities))
        if cls in ("corporate_record", "merger_agreement"):
            subclasses = {r.get("subclass") for r in held[doc_id] if r.get("subclass") is not None}
            missing = cls == "merger_agreement" and any(r.get("subclass") is None for r in held[doc_id])
            allowed = _subclass_names(doc.get("subclass"), doc.get("hub_subclass"))
            if missing or (subclasses and not subclasses <= allowed) or (len(subclasses) > 1 and len(allowed) < 2):
                problems.append(f"{doc_id}: corpus subclass differs from the document record's subclass")
        if cls != doc["doc_class"]:
            problems.append(f"{doc_id}: doc_class {doc['doc_class']!r} differs from the document "
                            f"record's {cls!r}")
        if not content_sha:
            problems.append(f"{doc_id}: the document record has no content_sha256; cannot verify the source")
        elif content_sha != doc["content_sha256"]:
            problems.append(f"{doc_id}: corpus text does not match the document record's content_sha256")
        if not doc_sha:
            problems.append(f"{doc_id}: the document record has no doc_sha; cannot verify the source")
        elif doc_sha != gl.doc_sha(text):
            problems.append(f"{doc_id}: corpus text does not match the document record's doc_sha")
        if filename != doc.get("filename"):
            problems.append(f"{doc_id}: source filename {doc.get('filename')!r} differs from the "
                            f"document record's {filename!r}")
    return problems


@_one_writer
def cmd_add(args: argparse.Namespace) -> int:
    """Append label, check and review passes for documents the catalog does not hold yet.

    Everything ``build`` checks is checked here with the same functions (pass roles, independence,
    the gate on the corpus text, reconcile, review resolution); ``build`` itself needs every
    source file and replaces both stores, which does not suit passes landing one batch at a time.
    Existing records are not rewritten. The manifest gains the new file names under ``sources`` and
    one ``additions`` entry; a later full ``build`` must be given the added files too.

    With ``--missing-fields`` the documents must already be in the catalog and every supplied
    ``(doc_id, field)`` key must be new; one collision refuses the whole add. The records' source
    identity (class, hashes, filename) must match, and only the new rows carry this add's binding.
    """
    missing_fields = bool(getattr(args, "missing_fields", False))
    corpus = Path(args.corpus)
    missing = [p for p in [*args.label, *args.check, *(args.review or [])] if not Path(p).is_file()]
    if missing:
        print("add refused: input files not found:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1
    problems: list[str] = []
    reviews = _load_reviews(args.review or [], problems)
    problems += _add_input_problems(args, reviews)
    if problems:
        print("add refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    gold, supp = gl.gold_dir(), gl.supplementary_dir()
    try:
        broken = [p for d in (gold, supp) if (d / "MANIFEST.json").is_file() for p in gl.verify_catalog(d)]
        if broken:
            raise _BuildError("add refused: the committed stores already fail their check:\n  " + "\n  ".join(broken))
        gmanifest, gdata = _load_store(gold, gl.SCHEMA, "catalog")
        smanifest, sdata = _load_store(supp, gl.SUPPLEMENTARY_SCHEMA, "supplementary store")
        problems = _add_problems(args, reviews, gdata, [gmanifest, smanifest], missing_fields=missing_fields)
        if problems:
            raise _BuildError("add refused:\n  " + "\n  ".join(problems))
        labelled = _validate_all(corpus, args.label)
        checked = _validate_all(corpus, args.check)
        known = {d["doc_id"] for d, *_ in labelled} | {d["doc_id"] for d, *_ in checked}
        unknown = sorted((_pass_doc_ids(args.label) | _pass_doc_ids(args.check)) - known)
        if unknown:
            raise _BuildError("add refused:\n  " + "\n  ".join(f"{d}: not in the corpus" for d in unknown))
        if missing_fields:
            problems = _missing_field_source_problems(labelled, checked, gdata)
            if problems:
                raise _BuildError("add refused:\n  " + "\n  ".join(problems))
        checks = {d["doc_id"]: (sub, res) for d, sub, res, _ in checked}
        binding = _schema_binding(args.revision)
        catalog, supplementary = _build_rows(labelled, checks, reviews, binding)
    except _BuildError as exc:
        print(exc, file=sys.stderr)
        return 1

    doc_ids = sorted(d["doc_id"] for d, *_ in labelled)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    merged = []
    for old, new in ((gdata, catalog), (sdata, supplementary)):
        merged.append({cls: [*old.get(cls, []), *new.get(cls, [])] for cls in sorted({*old, *new})})
    with _staging(gold) as gold_stage, _staging(supp) as supp_stage:
        drift = _rewrite_drift(gold_stage, gmanifest, {c: gdata[c] for c in catalog if c in gdata})
        drift += _rewrite_drift(supp_stage, smanifest, {c: sdata[c] for c in supplementary if c in sdata})
        if drift:
            print("add refused: " + "\n  ".join(drift), file=sys.stderr)
            return 1
        left = []
        for stage, source, old, data, new in ((gold_stage, gold, gmanifest, merged[0], catalog),
                                              (supp_stage, supp, smanifest, merged[1], supplementary)):
            files = {}
            for name, sha in old["files"].items():
                if Path(name).stem not in new:
                    (stage / name).write_bytes((source / name).read_bytes())
                    files[name] = sha
            files.update(_write_class_files(stage, {cls: data[cls] for cls in new}))
            manifest = _added_manifest(old, data, files, args, binding, now, doc_ids,
                                       missing_fields=missing_fields)
            (stage / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                                 encoding="utf-8")
            left += gl.verify_catalog(stage)
        if left:
            print("add refused: the extended stores fail their check; nothing was written:\n  "
                  + "\n  ".join(left), file=sys.stderr)
            return 1
        _swap_in_both(gold_stage, gold, supp_stage, supp)
    added = sum(len(v) for v in catalog.values())
    supp_rows = sum(len(v) for v in supplementary.values())
    if missing_fields:
        print(f"added {added} missing-field labels on {len(doc_ids)} documents; "
              f"supplementary: {supp_rows} rows")
    else:
        print(f"added {len(doc_ids)} documents: {added} labels; supplementary: {supp_rows} rows")
    print(f"MANIFEST sha256 {gl.manifest_sha(gold)}")
    return 0


def _supersedes_problem(rec: dict, decision: dict) -> str | None:
    """Why an in-place review line cannot settle ``rec`` (None: it can).

    A record no review has settled takes a plain line. A reviewed record is changed only by a
    line whose ``supersedes`` names the earlier review's verdict and the value it settled, so a
    second decision never lands on a label by accident and a stale replacement is refused.
    """
    earlier = rec.get("review")
    named = decision.get("supersedes")
    if not earlier:
        return "supersedes a review the record does not have" if named is not None else None
    if named is None:
        return ("already reviewed; replace that review with a line whose \"supersedes\" names its "
                "verdict and value")
    if not isinstance(named, dict) or named.get("verdict") != earlier.get("verdict") or named.get("value") != rec.get("value"):
        return (f"supersedes names {named!r}, but the record's review is {earlier.get('verdict')!r} "
                f"with value {rec.get('value')!r}; re-review it")
    return None


@_one_writer
def cmd_review(args: argparse.Namespace) -> int:
    """Apply review files to the committed catalog in place, without the label and check passes.

    Only ``accept`` and ``correct`` lines, each for a record no review has settled yet, or with
    ``"supersedes": {"verdict", "value"}`` naming the review it replaces (kept under
    ``review.supersedes``); a correction passes the same gate as in ``build`` (on the corpus text). The file names join
    ``sources.review`` in the manifest, so the next full ``build`` must be given them too.
    """
    gold = gl.gold_dir()
    problems: list[str] = []
    reviews = _load_reviews(args.review, problems)
    # A problem of a record this run reviews is what the review fixes; the result is verified below.
    problems += [p for p in gl.verify_catalog(gold) if not any(p.startswith(f"{d}.{f}:") for d, f in reviews)]
    problems += [f"{d}.{f}: in-place review takes accept or correct, not {r['verdict']!r} (use build)"
                 for (d, f), r in reviews.items() if r.get("verdict") not in ("accept", "correct")]
    if problems:
        print("review refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    manifest = json.loads((gold / "MANIFEST.json").read_text(encoding="utf-8"))
    data = {Path(name).stem: gl.read_jsonl(gold / name) for name in sorted(manifest["files"])}
    index = {(r["doc_id"], r["field"]): (cls, i) for cls, recs in data.items() for i, r in enumerate(recs)}
    rows, texts = _load_corpus(Path(args.corpus))
    by_doc = _rows_by_doc(rows)
    for key, decision in sorted(reviews.items()):
        if key not in index:
            problems.append(f"{key[0]}.{key[1]}: no catalog record")
            continue
        cls, i = index[key]
        rec = data[cls][i]
        row = by_doc.get(rec["doc_id"])
        if not row or row.get("expected") != cls or row.get("filename") != rec.get("filename"):
            problems.append(f"{key[0]}.{key[1]}: corpus identity differs from the label's")
            continue
        subclass = row.get("expected_subclass")
        if cls in ("corporate_record", "merger_agreement"):
            try:
                (gl._corporate_subclass if cls == "corporate_record" else gl._merger_subclass)(subclass)
            except KeyError as exc:
                problems.append(f"{key[0]}.{key[1]}: {exc}")
                continue
            if rec.get("subclass") not in _subclass_names(subclass, row.get("hub_subclass")):
                problems.append(f"{key[0]}.{key[1]}: corpus subclass differs from the label's")
                continue
        earlier = rec.get("review")
        why = _supersedes_problem(rec, decision)
        if why:
            problems.append(f"{key[0]}.{key[1]}: {why}")
            continue
        text = texts.get(rec.get("filename"))
        # the label's text, or that text with the email header restored above it (text_lineage)
        if text is None or not text_lineage.same_text(rec.get("doc_sha"), gl.doc_sha(text)):
            problems.append(f"{key[0]}.{key[1]}: the corpus text is missing or differs from the label's")
            continue
        try:
            # relabel=True: the catalog does not mark a field an --override pass relabelled, so an
            # in-place accept always names the value it reviewed (the build replays it either way).
            resolved = _resolve_decision(rec, decision, None, {"doc_id": rec["doc_id"], "doc_class": cls,
                                                               "subclass": subclass}, text,
                                         relabel=True)
        except _BuildError as exc:
            problems.append(str(exc))
            continue
        data[cls][i] = gl.apply_review(rec, resolved)
        if earlier:  # keep the review this one replaced, with the value it had settled
            data[cls][i]["review"]["supersedes"] = {**earlier, "value": rec.get("value")}
    if problems:
        print("review refused:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    # Stage the new catalog beside the old one and verify it there; the committed files are
    # replaced only when it passes (a failing review leaves the catalog and its reviews as they were).
    with _staging(gold) as stage:
        files = {f"{cls}.jsonl": gl.write_jsonl(stage / f"{cls}.jsonl", recs) for cls, recs in data.items()}
        manifest["files"] = files
        manifest["counts"] = _class_counts(data)
        manifest["sources"]["review"] = sorted({*manifest["sources"].get("review", []),
                                                *(Path(p).name for p in args.review)})
        manifest["reviewed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (stage / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        left = gl.verify_catalog(stage)
        if left:
            print("review refused: the reviewed catalog fails its check; nothing was written:\n  "
                  + "\n  ".join(left), file=sys.stderr)
            return 1
        _swap_in(stage, gold)
    print(f"reviewed {len(reviews)} labels in place; MANIFEST sha256 {gl.manifest_sha(gold)}")
    return 0


def cmd_disputes(args: argparse.Namespace) -> int:
    """A compact review sheet: every disputed field with both readings and nearby text."""
    corpus = Path(args.corpus)
    labels = _validate_all(corpus, args.label)
    checks = {d["doc_id"]: (sub, res) for d, sub, res, _ in _validate_all(corpus, args.check)}
    fields = set(args.fields or [])
    rows = []
    for doc, sub, res, text in labels:
        chk = checks.get(doc["doc_id"])
        records, _ = gl.reconcile(doc, text, res, chk[1] if chk else None, {}, {}, {})
        for rec in records:
            if rec["status"] != "disputed" or (fields and rec["field"] not in fields):
                continue
            spans = rec["evidence"] or []
            lo = min((sp["start"] for sp in spans), default=0)
            hi = max((sp["end"] for sp in spans), default=min(len(text), 300))
            ctx = text[max(0, lo - args.context): hi + args.context]
            rows.append({"doc_id": rec["doc_id"], "field": rec["field"], "label": rec["value"],
                         "label_absent": rec.get("absent_reason"), "check": rec["check"]["value"],
                         "check_gate": rec["check"]["gate_ok"], "chars": len(text),
                         "context": " ".join(ctx.split())})
    gl.write_jsonl(Path(args.out), rows)
    print(f"{len(rows)} disputed fields -> {args.out}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    problems = gl.verify_catalog(Path(args.dir) if args.dir else gl.gold_dir())
    for p in problems:
        print(p)
    print("ok" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def _overlay_out_problem(out: Path, gold: Path) -> str | None:
    """Why the overlay may not be written to ``out`` (None = fine). The export deletes the
    ``*.jsonl`` files already in ``out``, so it must not be a catalog directory or a directory
    some other tool keeps (a MANIFEST of another schema, or loose JSONL with none)."""
    resolved = out.resolve()
    for name, directory in (("the gold catalog", gold), ("the gold catalog", gl.gold_dir()),
                            ("the supplementary store", gl.supplementary_dir())):
        if resolved == directory.resolve():
            return f"overlay refused: --out {out} is {name} directory"
    manifest = out / "MANIFEST.json"
    if manifest.is_file():
        try:
            schema = json.loads(manifest.read_text(encoding="utf-8")).get("schema")
        except (ValueError, AttributeError):
            schema = None
        if schema != gl.OVERLAY_SCHEMA:
            return f"overlay refused: {manifest} has schema {schema!r}, not {gl.OVERLAY_SCHEMA!r}"
    elif out.is_dir() and any(out.glob("*.jsonl")):
        return f"overlay refused: {out} holds JSONL files and no MANIFEST.json"
    return None


def cmd_overlay(args: argparse.Namespace) -> int:
    """Export the catalog as EDA overlay records (candidates for Mailroom-Corpus-EDA)."""
    gold = Path(args.dir) if args.dir else gl.gold_dir()
    problems = gl.verify_catalog(gold)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    schema = json.loads((gold / "MANIFEST.json").read_text(encoding="utf-8")).get("schema")
    if schema != gl.SCHEMA:
        print(f"overlay refused: {gold} is a {schema!r} catalog, not {gl.SCHEMA!r}", file=sys.stderr)
        return 1
    gate_run = f"gold-labels-{gl.manifest_sha(gold)[:12]}"
    out = Path(args.out) if args.out else gold.parent / "gold-overlay"
    refusal = _overlay_out_problem(out, gold)
    if refusal:
        print(refusal, file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    for stale in out.glob("*.jsonl"):
        stale.unlink()
    files, counts = {}, {}
    for path in sorted(gold.glob("*.jsonl")):
        recs = gl.overlay_records(gl.read_jsonl(path), gate_run=gate_run)
        files[path.name] = gl.write_jsonl(out / path.name, recs)
        c: collections.Counter = collections.Counter()
        for r in recs:
            for lab in r["labels"].values():
                c[lab["basis"]] += 1
        counts[path.stem] = dict(sorted(c.items()))
    manifest = {
        "schema": gl.OVERLAY_SCHEMA,
        "status": "near-gold candidates for the Mailroom-Corpus-EDA master copy; gold only with a "
                  "reviewer's initials there (EDA #65)",
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "builder": "scripts/gold_labels.py overlay",
        "gate_run": gate_run,
        "catalog_manifest_sha256": gl.manifest_sha(gold),
        "rules": {"truth_statuses": [], "exported_statuses": ["near_gold"],
                  "near_empty_chars": gl.NEAR_EMPTY_CHARS},
        "counts": counts,
        "files": files,
    }
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"overlay: {sum(sum(v.values()) for v in counts.values())} labels; "
          f"MANIFEST sha256 {gl.manifest_sha(out)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    q = sub.add_parser("queue")
    q.add_argument("--corpus", required=True)
    q.add_argument("--revision", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--tiers", nargs="+", default=["tier1", "tier2"])
    q.set_defaults(fn=cmd_queue)

    b = sub.add_parser("batch")
    b.add_argument("--queue", required=True)
    b.add_argument("--corpus", required=True)
    b.add_argument("--doc-class", required=True)
    b.add_argument("--size", type=int, default=25)
    b.add_argument("--limit", type=int)
    b.add_argument("--max-chars", type=int)
    b.add_argument("--max-batch-chars", type=int, help="start a new batch before this many characters")
    b.add_argument("--skip", nargs="*", help="submission files whose documents are already labelled")
    b.add_argument("--cuad-pointers", action="store_true",
                   help="add each contract field's CUAD clause offsets as 'pointers' (for label passes only)")
    b.add_argument("--out", required=True)
    b.set_defaults(fn=cmd_batch)

    v = sub.add_parser("validate")
    v.add_argument("--corpus", required=True)
    v.add_argument("--submissions", nargs="+", required=True)
    v.add_argument("--verbose", action="store_true")
    v.set_defaults(fn=cmd_validate)

    bd = sub.add_parser("build")
    bd.add_argument("--corpus", required=True)
    bd.add_argument("--revision", required=True)
    bd.add_argument("--label", nargs="+", required=True)
    bd.add_argument("--check", nargs="*")
    bd.add_argument("--review", nargs="*")
    bd.add_argument("--override", nargs="*", help="relabel passes whose fields replace earlier label passes")
    bd.set_defaults(fn=cmd_build)

    ad = sub.add_parser("add", help="append passes for new documents, or new fields on existing ones")
    ad.add_argument("--corpus", required=True)
    ad.add_argument("--revision", required=True, help="dataset revision the added records are bound to")
    ad.add_argument("--label", nargs="+", required=True)
    ad.add_argument("--check", nargs="+", required=True)
    ad.add_argument("--review", nargs="*")
    ad.add_argument("--missing-fields", action="store_true",
                    help="add only fields the catalog does not hold yet on documents it already holds")
    ad.set_defaults(fn=cmd_add, override=None, missing_fields=False)

    rv = sub.add_parser("review", help="apply accept/correct review files to the committed catalog in place")
    rv.add_argument("--corpus", required=True)
    rv.add_argument("--review", nargs="+", required=True)
    rv.set_defaults(fn=cmd_review)

    ds = sub.add_parser("disputes")
    ds.add_argument("--corpus", required=True)
    ds.add_argument("--label", nargs="+", required=True)
    ds.add_argument("--check", nargs="+", required=True)
    ds.add_argument("--fields", nargs="*")
    ds.add_argument("--context", type=int, default=250)
    ds.add_argument("--out", required=True)
    ds.set_defaults(fn=cmd_disputes)

    c = sub.add_parser("check")
    c.add_argument("--dir", help="catalog directory: data/labels/gold (default) or gold-supplementary")
    c.set_defaults(fn=cmd_check)

    ov = sub.add_parser("overlay", help="export near-gold candidates in EDA's overlay shape")
    ov.add_argument("--dir", help="catalog directory (default data/labels/gold)")
    ov.add_argument("--out", help="output directory (default data/labels/gold-overlay)")
    ov.set_defaults(fn=cmd_overlay)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
