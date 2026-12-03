#!/usr/bin/env python3
"""Build the mislabel catalogue: label failure patterns per class, subclass and field.

The catalogue reads only files already in the repository (no network, no model call) and
lists, for every label failure the review and repair records show, the pattern, how many
documents it hit and which files say so. It never writes document text, label values or
names: every string it writes is a field or class token, a fixed pattern phrase, a count or
a repo-relative path. Patterns on fields outside the bare-bones schema
(``config/extraction/core_fields_v1.json``) are listed only as counts per field.

    .venv/bin/python scripts/mislabel_catalogue.py            # rewrite reports/labels/mislabel-catalogue.{json,md}
    .venv/bin/python scripts/mislabel_catalogue.py --check    # exit 1 when the committed files are stale

Origins (where the wrong label lived):

- ``hub``: a published Hub value that a reviewed decision replaced in the label-repaired release.
- ``near_gold``: a near-gold catalog label (label pass) that review corrected, rejected or withdrew.
- ``reviewed``: an earlier review decision that a later review, the owner or a consensus vote overturned.

A consensus vote is counted under the layer that held the value it overturned (the Hub value an
interim review corrected, the label pass a near-gold review corrected, an earlier review), with the
pattern ``policy vote: <group>`` in place of that cell's shape, so one correction counts once. Only a
vote whose overturned value no layer holds counts as ``reviewed``. A pass value that an earlier review
confirmed and a later review corrected counts under ``near_gold`` and ``reviewed``: two workflow
parts (the pass and the confirming review) let the same value through.
- ``interim``: an interim truth label the interim audit found wrong, format-only or a policy question.
- ``builder_rule``: a value the release builder generated that a reviewed label overruled, or that a
  hand-read staged-cut correction replaced.

The repair for each core-field pattern is in ``REPAIRS`` below (the workflow part that let it
through and the change that closes it); see ``docs/gold-labels/NEAR_GOLD_PLAYBOOK.md``.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Iterator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "mailroom.mislabel_catalogue/v1"
OUT_JSON = "reports/labels/mislabel-catalogue.json"
OUT_MD = "reports/labels/mislabel-catalogue.md"

CORE = "config/extraction/core_fields_v1.json"
PROVENANCE = ("reports/datasets/mailroom-dataset-v9.3-label-repaired/"
              "mailroom_dataset_v9.3_label_repaired_label_provenance.csv")
CATALOG_DIR = "data/labels/gold"
REVIEW_DIR = "data/labels/review"
ARTIFACT_DIR = "data/labels/repair-artifacts"
SUBCLASS_CORRECTIONS = f"{REVIEW_DIR}/subclass_corrections.jsonl"
INTERIM_REVIEWS = f"{REVIEW_DIR}/interim_reviews.jsonl"
INTERIM_AUDIT = f"{REVIEW_DIR}/interim_audit.jsonl"
VERDICTS = f"{REVIEW_DIR}/verdicts.jsonl"
HUMAN_REVIEWS = f"{REVIEW_DIR}/human_reviews.jsonl"
CONSENSUS = f"{REVIEW_DIR}/consensus_votes.jsonl"
VALIDATION_CORRECTIONS = f"{REVIEW_DIR}/validation_corrections.jsonl"
HEADER_ALIGNMENT = f"{REVIEW_DIR}/header_alignment_near_gold.jsonl"
#: review files whose (doc_id, field) keys are cross-referenced as extra evidence for an event
CROSS_REFERENCE = (
    f"{REVIEW_DIR}/decisions.jsonl",
    f"{REVIEW_DIR}/decisions_supersede.jsonl",
    HEADER_ALIGNMENT,
    f"{REVIEW_DIR}/contract_value_review.jsonl",
    f"{REVIEW_DIR}/label_notes.jsonl",
    VERDICTS,
)

ORIGINS = ("hub", "near_gold", "interim", "reviewed", "builder_rule")
HUB_SOURCE = "hub_v9.3"
#: release sources that hold a reviewed or two-pass label (``reviewed_over_hub`` in the builder)
REVIEWED_SOURCES = frozenset({"near_gold_reviewed", "near_gold_two_pass", "interim_reviewed", "owner_review",
                              "interim_correction", "subclass_review"})
#: release sources the builder computes itself
GENERATED_SOURCES = frozenset({"generated_rule", "generated_derived", "cuad_span"})
HEADER_FIELDS = frozenset({"sender", "recipient", "additional_recipients", "communication_date"})

_TOKEN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_DOC = re.compile(r"^DOC-[0-9a-f]{6,64}$")

#: Files that record an audit finding in prose. The script checks that each still holds its anchor
#: and adds the file to the evidence of the (class, field) entries it concerns. Counts never come
#: from these files.
PROSE_LINKS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("CHANGELOG.md", "column-reading", (("contract", "signatories"), ("merger_agreement", "signatories"))),
    ("CHANGELOG.md", "CUAD term and renewal clauses split", (("contract", "term_length"), ("contract", "renewal_terms"))),
    ("CHANGELOG.md", "Contract party and signer conventions", (("contract", "parties"), ("contract", "signatories"))),
    ("config/staged_overlays.yaml", "appended-instrument signer ruling",
     (("contract", "signatories"), ("merger_agreement", "signatories"))),
    ("config/staged_overlays.yaml", "instrument_kind", (("corporate_record", "instrument_kind"),)),
    ("config/staged_overlays.yaml", "subclass corrections", (("correspondence", "subclass"),)),
    ("config/staged_overlays.yaml", "signing or dated-as-of date is not the effective_date",
     (("contract", "effective_date"), ("merger_agreement", "effective_date"))),
)

#: Scoring hotfixes that exist because a label convention was unclear: (id, class, field, convention).
SHF_CONVENTIONS: tuple[tuple[str, str, str, str], ...] = (
    ("SHF-013", "*", "subclass", "the Hub subclass is wrong on reviewed documents; the reviewed subclass picks the schema"),
    ("SHF-017", "correspondence", "sender", "a contact may be labelled as an address or as a display name"),
    ("SHF-017", "correspondence", "recipient", "a contact may be labelled as an address or as a display name"),
    ("SHF-019", "correspondence", "sender", "header truth the document text does not show"),
    ("SHF-019", "correspondence", "recipient", "header truth the document text does not show"),
    ("SHF-019", "correspondence", "communication_date", "header truth the document text does not show"),
    ("SHF-025", "merger_agreement", "agreement_date", "the signing date is a schema extension the owner ruled in"),
    ("SHF-026", "corporate_record", "jurisdiction", "a label on a field the document's subclass schema does not offer"),
    ("SHF-033", "contract", "parties", "a party copied with its role words is the same party"),
    ("SHF-033", "merger_agreement", "parties", "a party copied with its role words is the same party"),
)
SHF_DOC = "docs/scoring-hotfixes.md"

# ---------------------------------------------------------------------------------------------
# Repairs: for each core-field pattern family, the workflow part that let it through and the
# repair. Keys are (doc_class, field, family); "*" matches any class. The family is the pattern
# without its tag (see ``family``). Wording repairs name the page and section; check repairs
# name the gate check and its test, and only where a planted wrong label of that pattern shows the
# check flags it (``check_pairings``; ``PLANTED`` in ``tests/test_gold_labels_conventions.py``).
# ---------------------------------------------------------------------------------------------
BRIEF = "docs/gold-labels/PASS_BRIEF_TEMPLATE.md"
PLAYBOOK = "docs/gold-labels/NEAR_GOLD_PLAYBOOK.md"
ERRATA = "docs/gold-labels/LABELING_GUIDE_ERRATA.md"


def _r(gap: str, repair: str, status: str = "repaired") -> dict[str, str]:
    return {"workflow_gap": gap, "repair": repair, "status": status}


FIELD_RULES = f"{BRIEF}, 'Field rules from the mislabel catalogue'"
CHECKS = "scripts/gold_labels.py validate, convention flag"

_HEADER = _r(
    "pass brief: passes read the headerless v9.3 text, and no rule named the top message's restored header as "
    "the source of sender, recipients and date",
    f"{FIELD_RULES} (correspondence): read the restored header of text revision cb1e8c98; the body is used only "
    "when the document has no header",
)
_HEADER_REVIEW = _r(
    "review: the reviewer read the same headerless text as the passes, so it confirmed text-only values",
    f"{PLAYBOOK}, 'Validate, find disputes, review': reviewers read the text revision the brief names (the "
    f"restored header for correspondence) and the field rules in {BRIEF}",
)
_REPLY = _r(
    "pass brief: no rule for a reply typed above quoted mail or a forward, so a quoted message's people or date "
    "were taken",
    f"{FIELD_RULES} (correspondence): label the top message only; never a quoted or forwarded message's sender, "
    "addressee or date",
)
_RECIPIENT = _r(
    "pass brief: recipient scope left to the labeler (primary addressee vs copies, display names vs addresses)",
    f"{FIELD_RULES} (correspondence): recipient is the top message's first To addressee as one name in "
    "first-last order; copies belong to additional_recipients",
)
_SENDER = _r(
    "pass brief: sender scope left to the labeler (several people, a department mentioned in the body)",
    f"{FIELD_RULES} (correspondence): sender is one name, the top message's author or the issuing body named as "
    "speaking; a department merely mentioned is not a sender",
)
_SUBS = _r(
    "pass brief: subsidiary entries were quoted in part, so a short legal name merged into a longer one",
    f"{FIELD_RULES} (corporate records): quote each complete subsidiary entry; distinct legal names stay distinct",
)
_GENERIC = _r(
    "gate: a generic salutation passes the token check as a recipient",
    f"{CHECKS} 'generic_addressee' (tests/test_gold_labels_conventions.py) and {FIELD_RULES} (correspondence)",
    "repaired_check",
)
_SUBCLASS = _r(
    "Hub subclass taken as given: a misrouted document is labelled and scored on the wrong schema",
    f"{FIELD_RULES} (all classes): a pass that finds the text contradicts its batch subclass labels against "
    "the batch subclass and writes subclass_doubt in supplementary.notes for a subclass review",
)
_SIGNER = _r(
    "pass brief: no rule for side-by-side signature columns, witnesses, notaries or appended instruments",
    f"{FIELD_RULES} (contracts): every signature column; stop at an appended guaranty, consent, "
    "acknowledgment or joinder; a witness, attester or notary is not a signatory",
)
_PARTY_GAP = "pass brief: role words and limited-purpose signers were not separated from contracting parties"
_PARTY_RULE = (f"{FIELD_RULES} (contracts and mergers): each party once, by its legal name, no role words; a "
               "limited-purpose guarantor or joinder signer is not a party")
_PARTY = _r(_PARTY_GAP, _PARTY_RULE)
#: a party replaced because it carried role words: the one party shape a check flags
_PARTY_CHECK = _r(_PARTY_GAP, f"{CHECKS} 'party_role_words' (tests/test_gold_labels_conventions.py) and "
                  f"{_PARTY_RULE}", "repaired_check")
_DATE_AGREE = _r(
    "pass brief: a recited earlier agreement's date or an unrelated clause's date passed the date gate",
    f"{FIELD_RULES} (contracts and mergers): agreement_date is this agreement's own date (preamble or "
    "dated-as-of line), quoted with the sentence that ties it to the agreement",
)
_DATE_GENERIC = _r(
    "gate: a date token found anywhere in the text passes, whatever clause it sits in",
    f"{FIELD_RULES} (all classes): quote the sentence that ties the date to the field",
)
_DATE_CORP = _r(
    "labeling guide: the corporate effective-date rule differs from the contract and merger rule and was not "
    "stated beside it",
    f"{ERRATA}, 'Conventions settled by review': corporate effective_date keeps the record's own signing or "
    "as-of date when no effective, adoption or filing date is stated",
)
_ABSENT = _r(
    "pass brief: absence was declared without a full read or anchor search",
    f"{BRIEF}, 'How to read': absence only after a full read or the anchor search, with the anchors in "
    "supplementary.source_read",
)
_SPURIOUS = _r(
    "gate: a value whose tokens occur somewhere in the text passes even when that text does not state the field",
    f"{FIELD_RULES} (all classes): a blank, a template placeholder or another clause's value is not a value; "
    "leave the field absent with its reason",
)
_FORMAT = _r(
    "pass brief: equivalent forms (case, punctuation, name order, date form) were left to each pass",
    f"{FIELD_RULES} (all classes): dates YYYY-MM-DD, names as printed in first-last order, no role words",
)
_ENTITY = _r(
    "pass brief: corporate entity_name was taken from the EDGAR filer or a cover page, not the record itself",
    f"{FIELD_RULES} (corporate records): entity_name is the entity the record itself names, never the filer; "
    "null when the record names none",
)
_JURIS = _r(
    "pass brief: jurisdiction was labelled on a subclass whose schema excludes it",
    f"{FIELD_RULES} (corporate records): label only the effective schema's fields; subsidiary_list has no "
    "jurisdiction",
)
_KIND_GAP = "pass brief and gate: instrument_kind took the instrument's title; the gate does not check the closed list"
#: a title in place of the schema word is outside the closed list, so the check flags it
_KIND_CHECK = _r(_KIND_GAP, f"{CHECKS} 'closed_vocabulary' (tests/test_gold_labels_conventions.py) and {BRIEF}, "
                 "'Value rules that bite'", "repaired_check")
#: another schema word chosen is inside the closed list: no check sees it
_KIND = _r(_KIND_GAP, f"{FIELD_RULES} (corporate records): instrument_kind is one of the five schema words, "
           "never the instrument's title")
_REJECT = _r(
    "playbook: single-pass, parser-agreed or token-matched labels were admitted without a source review",
    f"{PLAYBOOK}, 'Mislabel catalogue': risk-triggered agreements and every single-pass label get a source "
    "review before admission",
)
_POLICY = _r(
    "labeling guide: the convention was not written down until a consensus vote settled it",
    f"{ERRATA}, 'Conventions settled by review'",
)
_OPEN_BUILDER = _r(
    "builder rule: a pattern extraction disagrees with the reviewed label; generated values are not reviewed",
    "open: the reviewed label already wins (reviewed_over_hub); a rule change belongs to the release builder, "
    "not to the labeling workflow",
    "open",
)

REPAIRS: dict[tuple[str, str, str], dict[str, str]] = {}
#: origin-specific overrides, looked up first: (doc_class, field, tag or family, origin)
REPAIRS_BY_ORIGIN: dict[tuple[str, str, str, str], dict[str, str]] = {
    ("correspondence", f, "header not read", "reviewed"): _HEADER_REVIEW
    for f in ("sender", "recipient", "communication_date")
}


def _add(classes: Iterable[str], fields: Iterable[str], families: Iterable[str], repair: dict[str, str]) -> None:
    for c in classes:
        for f in fields:
            for fam in families:
                REPAIRS[(c, f, fam)] = repair


_SHAPES_VALUE = ("different value chosen", "different date chosen", "different amount chosen",
                 "truncated value", "over-extended value")
_SHAPES_LIST = ("over-inclusive list", "incomplete list", "list items replaced")
_CORR = ("sender", "recipient", "communication_date")
_add(["correspondence"], _CORR, ["header not read"], _HEADER)
_add(["correspondence"], _CORR, ("missed value", "spurious value", "wrong message", *_SHAPES_VALUE), _REPLY)
_add(["correspondence"], ["recipient"], ("different value chosen", "over-extended value", "truncated value",
     "over inclusive", *_SHAPES_LIST), _RECIPIENT)
_add(["correspondence"], ["recipient"], ("generic addressee",), _GENERIC)
_add(["correspondence"], ["sender"], ("over inclusive", "generic addressee"), _SENDER)
_add(["corporate_record"], ["subsidiaries"], (*_SHAPES_LIST, "list format only"), _SUBS)
_add(["*"], ["*"], ("policy",), _r(
    "labeling guide: the convention was an open policy question when the label was made",
    f"{ERRATA}, 'Conventions settled by review'"))
_add(["*"], ["subclass"], ["subclass misrouted"], _SUBCLASS)
_add(["contract"], ["signatories"], ("missed value", "spurious value", *_SHAPES_LIST, *_SHAPES_VALUE), _SIGNER)
_add(["contract", "merger_agreement"], ["parties"], ("missed value", "spurious value", "over-inclusive list",
     "incomplete list", *_SHAPES_VALUE, "format only", "list format only"), _PARTY)
_add(["contract", "merger_agreement"], ["parties"], ("list items replaced",), _PARTY_CHECK)
_add(["contract", "merger_agreement"], ["agreement_date"], ("different date chosen", "truncated value"),
     _DATE_AGREE)
_add(["corporate_record"], ["effective_date"], ("different date chosen", "spurious value"), _DATE_CORP)
_add(["*"], ["outside_date", "date_of_loss", "communication_date"], ("different date chosen",), _DATE_GENERIC)
_add(["corporate_record"], ["entity_name"], ("different value chosen", "truncated value", "over-extended value",
     "spurious value"), _ENTITY)
_add(["corporate_record"], ["jurisdiction"], ("spurious value", "outside subclass schema"), _JURIS)
_add(["corporate_record"], ["instrument_kind"], ("over-extended value",), _KIND_CHECK)
_add(["corporate_record"], ["instrument_kind"], ("different value chosen",), _KIND)
_add(["*"], ["*"], ("missed value",), _ABSENT)
_add(["*"], ["*"], ("spurious value",), _SPURIOUS)
_add(["*"], ["*"], ("format only", "list format only"), _FORMAT)
_add(["*"], ["*"], ("rejected by review",), _REJECT)
_add(["*"], ["*"], ("policy vote",), _POLICY)
_add(["*"], ["*"], ("builder rule overruled",), _OPEN_BUILDER)
REPAIRS[("*", "*", "policy vote: held")] = _r(
    "held labels: each was settled one by one by a consensus vote; no convention was recorded",
    "open: the votes name no rule to write into the brief; a gold gate round reviews these cells",
    "open",
)

_DEFAULT_REPAIR = _r(
    "not attributed: the records give no kind for this failure",
    "open: no workflow step can be named without reading the affected cells",
    "open",
)


def repair_for(doc_class: str, field: str, pattern: str, origin: str = "") -> dict[str, str]:
    fam = family(pattern)
    tag = pattern.split(": ", 1)[0] if ": " in pattern else ""
    for name in (tag, fam):
        hit = REPAIRS_BY_ORIGIN.get((doc_class, field, name, origin))
        if name and hit:
            return hit
    if tag and ("*", "*", pattern) in REPAIRS:
        return REPAIRS[("*", "*", pattern)]
    for key in ((doc_class, field, tag), ("*", field, tag), (doc_class, "*", tag), ("*", "*", tag),
                (doc_class, field, fam), ("*", field, fam), (doc_class, "*", fam), ("*", "*", fam)):
        if key[2] and key in REPAIRS:
            return REPAIRS[key]
    return _DEFAULT_REPAIR


def check_pairings() -> set[tuple[str, str, str, str]]:
    """(doc_class, field, pattern family, check) for every repair filed as ``repaired_check``.

    Each pairing needs a planted wrong label of that pattern that the check flags
    (``PLANTED`` in ``tests/test_gold_labels_conventions.py``).
    """
    keyed = [*REPAIRS.items(), *(((c, f, fam), rep) for (c, f, fam, _o), rep in REPAIRS_BY_ORIGIN.items())]
    return {(c, f, fam, check) for (c, f, fam), rep in keyed if rep["status"] == "repaired_check"
            for check in re.findall(r"'([a-z_]+)'", rep["repair"])}


def family(pattern: str) -> str:
    """The shape part of a pattern (``"header not read: missed value"`` -> ``"missed value"``)."""
    return pattern.rsplit(": ", 1)[-1]


# ---------------------------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------------------------

def _read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                yield rec


def _token(value: Any) -> str | None:
    """A class, subclass or field name, or None when the value is not a plain token."""
    if isinstance(value, str) and _TOKEN.match(value):
        return value
    return None


def _doc(value: Any) -> str | None:
    return value if isinstance(value, str) and _DOC.match(value) else None


def _parse(value: Any) -> Any:
    if isinstance(value, str):
        s = value.strip()
        if s[:1] in "[{":
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                return value
    return value


def _empty(value: Any) -> bool:
    value = _parse(value)
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in ("", "null", "none", "nan", "n/a")
    if isinstance(value, (list, dict)):
        return all(_empty(v) for v in (value.values() if isinstance(value, dict) else value)) or not value
    return False


def _canon(value: Any) -> str:
    s = str(value).casefold()
    s = re.sub(r"[^0-9a-z]+", " ", s)
    s = re.sub(r"^(the )", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def _items(value: Any) -> list[str] | None:
    value = _parse(value)
    if isinstance(value, list):
        return [_canon(v.get("name", v) if isinstance(v, dict) else v) for v in value if not _empty(v)]
    return None


def _vkey(value: Any) -> str | tuple[str, ...]:
    """A comparable form of a value (a sorted item set for a list), to find the layer that held it."""
    if _empty(value):
        return ""
    items = _items(value)
    return tuple(sorted(set(items))) if items is not None else _canon(_parse(value))


def shape(before: Any, after: Any, ftype: str = "") -> str | None:
    """How a corrected value differs from the wrong one, as a fixed phrase (no value is returned)."""
    if _empty(before) and _empty(after):
        return None
    if _empty(before):
        return "missed value"
    if _empty(after):
        return "spurious value"
    a, b = _items(before), _items(after)
    if a is not None or b is not None:
        sa = set(a if a is not None else [_canon(_parse(before))])
        sb = set(b if b is not None else [_canon(_parse(after))])
        if sa == sb:
            return "list format only"
        if sb < sa:
            return "over-inclusive list"
        if sa < sb:
            return "incomplete list"
        return "list items replaced"
    ca, cb = _canon(before), _canon(after)
    if ca == cb:
        return "format only"
    if ca and ca in cb:
        return "truncated value"
    if cb and cb in ca:
        return "over-extended value"
    if ftype == "date" or re.fullmatch(r"\d{4}( \d{1,2}){0,2}", ca):
        return "different date chosen"
    if ftype == "money":
        return "different amount chosen"
    return "different value chosen"


class Inputs:
    """Every file read, with its sha256, so a stale catalogue is detectable."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.read: dict[str, str] = {}

    def path(self, rel: str) -> Path:
        p = self.root / rel
        if p.is_file():
            self.read[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        return p

    def glob(self, rel_dir: str, pattern: str) -> list[str]:
        base = self.root / rel_dir
        if not base.is_dir():
            return []
        return sorted(p.relative_to(self.root).as_posix() for p in base.glob(pattern) if p.is_file())


class Events:
    def __init__(self) -> None:
        # (origin, doc_id, field, pattern) -> {"doc_class", "subclass", "sources"}
        self.by_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def add(self, origin: str, doc_id: str | None, doc_class: str | None, field: str | None,
            pattern: str | None, source: str, subclass: str | None = None) -> None:
        if not (doc_id and doc_class and field and pattern):
            return
        key = (origin, doc_id, field, pattern)
        ev = self.by_key.setdefault(key, {"doc_class": doc_class, "subclass": subclass, "sources": set()})
        ev["sources"].add(source)

    def settle(self, origin: str, doc_id: str | None, doc_class: str | None, field: str | None, pattern: str,
               source: str) -> None:
        """Record a correction that settles this cell at ``origin``: it replaces the cell's shape events there."""
        if not (doc_id and doc_class and field):
            return
        merged: set[str] = set()
        for key in [k for k in self.by_key if k[:3] == (origin, doc_id, field) and k[3] != "rejected by review"]:
            merged |= self.by_key.pop(key)["sources"]
        self.add(origin, doc_id, doc_class, field, pattern, source)
        self.by_key[(origin, doc_id, field, pattern)]["sources"] |= merged

    def keys_for(self, doc_id: str, field: str) -> list[tuple[str, str, str, str]]:
        return [k for k in self.by_key if k[1] == doc_id and k[2] == field]


# ---------------------------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------------------------

def _core(inputs: Inputs) -> tuple[dict[str, dict[str, str]], dict[tuple[str, str], dict[str, str]],
                                   dict[tuple[str, str], set[str]]]:
    p = inputs.path(CORE)
    if not p.is_file():
        return {}, {}, {}
    data = json.loads(p.read_text(encoding="utf-8"))
    core: dict[str, dict[str, str]] = {}
    adds: dict[tuple[str, str], dict[str, str]] = {}
    excl: dict[tuple[str, str], set[str]] = {}
    for cls, spec in sorted(data.get("classes", {}).items()):
        core[cls] = {f: v.get("type", "") for f, v in spec.get("core", {}).items()}
        for sub, s in spec.get("subclasses", {}).items():
            adds[(cls, sub)] = {f: v.get("type", "") for f, v in s.get("add", {}).items()}
            excl[(cls, sub)] = set(s.get("exclude", []))
    return core, adds, excl


def _doc_index(inputs: Inputs) -> tuple[dict[str, str], dict[str, str], list[dict[str, str]]]:
    """doc_id -> class and reviewed subclass, from the release provenance and the catalog."""
    classes: dict[str, str] = {}
    subclasses: dict[str, str] = {}
    rows: list[dict[str, str]] = []
    p = inputs.path(PROVENANCE)
    if p.is_file():
        with p.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                did, cls = _doc(row.get("document_id")), _token(row.get("doc_class"))
                if not (did and cls):
                    continue
                classes[did] = cls
                if row.get("field") == "subclass" and _token(row.get("value")):
                    subclasses[did] = row["value"]
                rows.append(row)
    for rel in inputs.glob(CATALOG_DIR, "*.jsonl"):
        for rec in _read_jsonl(inputs.path(rel)):
            did, cls = _doc(rec.get("doc_id")), _token(rec.get("doc_class"))
            if did and cls:
                classes.setdefault(did, cls)
                if _token(rec.get("subclass")):
                    subclasses.setdefault(did, rec["subclass"])
    return classes, subclasses, rows


def _hub_and_builder(events: Events, rows: list[dict[str, str]], types: dict[tuple[str, str], str],
                     held: dict[tuple[str, str], dict[Any, str]]) -> None:
    for row in rows:
        did, cls, field = _doc(row.get("document_id")), _token(row.get("doc_class")), _token(row.get("field"))
        if not (did and cls and field) or not row.get("votes"):
            continue
        try:
            votes = json.loads(row["votes"])
        except json.JSONDecodeError:
            continue
        chosen, value = row.get("chosen_source", ""), row.get("value")
        ftype = types.get((cls, field), "")
        for src, held_value in sorted(votes.items()):
            key, origin = _vkey(held_value), _origin_of(src)
            have = held[(did, field)].get(key)
            if src != chosen and (have is None or ORIGINS.index(origin) < ORIGINS.index(have)):
                held[(did, field)][key] = origin
        if HUB_SOURCE in votes and chosen and chosen != HUB_SOURCE and chosen in REVIEWED_SOURCES:
            if field == "subclass":
                pat = "subclass misrouted" if _canon(votes[HUB_SOURCE]) != _canon(value) else None
            else:
                pat = shape(votes[HUB_SOURCE], value, ftype)
            if pat and pat not in ("format only", "list format only"):
                events.add("hub", did, cls, field, pat, PROVENANCE)
        if chosen in REVIEWED_SOURCES:
            for src in sorted(GENERATED_SOURCES & set(votes)):
                pat = shape(votes[src], value, ftype)
                if pat and pat not in ("format only", "list format only"):
                    events.add("builder_rule", did, cls, field, f"builder rule overruled: {pat}", PROVENANCE)


def _release_cells(rows: list[dict[str, str]]) -> dict[tuple[str, str], tuple[str, str]]:
    return {(row["document_id"], row["field"]): (row.get("chosen_source", ""), row.get("value", ""))
            for row in rows if row.get("document_id") and row.get("field")}


def _origin_of(source: str) -> str:
    if source == HUB_SOURCE or source in ("interim_derived",):
        return "hub"
    if source.startswith("near_gold") or source.startswith("gold_"):
        return "near_gold"
    if source.startswith("interim"):
        return "interim"
    if source in GENERATED_SOURCES:
        return "builder_rule"
    return "reviewed"


def build(root: Path) -> dict[str, Any]:
    inputs = Inputs(root)
    core, adds, excl = _core(inputs)
    classes, subclasses, rows = _doc_index(inputs)
    types = {(c, f): t for c, fs in core.items() for f, t in fs.items()}
    for (c, _s), fs in adds.items():
        for f, t in fs.items():
            types[(c, f)] = t
    events = Events()
    #: (doc_id, field) -> {value key: origin of the layer that held that value}, for consensus votes
    held: dict[tuple[str, str], dict[Any, str]] = collections.defaultdict(dict)

    def hold(origin: str, did: str | None, field: str | None, value: Any) -> None:
        """The earliest layer that held a value (empty included) keeps it (``ORIGINS`` order: Hub first)."""
        if did and field:
            have = held[(did, field)].get(_vkey(value))
            if have is None or ORIGINS.index(origin) < ORIGINS.index(have):
                held[(did, field)][_vkey(value)] = origin

    def cls_of(rec: dict[str, Any], did: str | None) -> str | None:
        return _token(rec.get("doc_class")) or _token(rec.get("class")) or (classes.get(did) if did else None)

    # hub and builder_rule: the release provenance
    _hub_and_builder(events, rows, types, held)

    # hub: reviewed subclass and interim corrections of Hub values
    for rec in _read_jsonl(inputs.path(SUBCLASS_CORRECTIONS)):
        did = _doc(rec.get("doc_id"))
        if rec.get("verdict") == "correct":
            events.add("hub", did, cls_of(rec, did), "subclass", "subclass misrouted", SUBCLASS_CORRECTIONS)
    header_keys: set[tuple[str, str]] = set()
    for rec in _read_jsonl(inputs.path(INTERIM_REVIEWS)):
        did, field = _doc(rec.get("doc_id")), _token(rec.get("field"))
        if rec.get("basis") == "original_header" and did and field:
            header_keys.add((did, field))
        if rec.get("status") == "correction" and "hub_value" in rec:
            hold("hub", did, field, rec.get("hub_value"))
            pat = shape(rec.get("hub_value"), rec.get("value"), types.get((cls_of(rec, did) or "", field or ""), ""))
            events.add("hub", did, cls_of(rec, did), field, pat, INTERIM_REVIEWS)
    for rec in _read_jsonl(inputs.path(HEADER_ALIGNMENT)):
        did, field = _doc(rec.get("doc_id")), _token(rec.get("field"))
        if did and field:
            header_keys.add((did, field))
    for rec in _read_jsonl(inputs.path(VERDICTS)):
        did, field = _doc(rec.get("doc_id")), _token(rec.get("field"))
        if rec.get("verdict") == "filled_from_original_header" and did and field:
            header_keys.add((did, field))
        if rec.get("verdict") in ("corrected", "human_corrected") and "hub_value" in rec:
            hold("hub", did, field, rec.get("hub_value"))
            pat = shape(rec.get("hub_value"), rec.get("value"))
            events.add("hub", did, cls_of(rec, did), field, pat, VERDICTS)

    # near_gold and reviewed: the catalog's review records
    for rel in inputs.glob(CATALOG_DIR, "*.jsonl"):
        for rec in _read_jsonl(inputs.path(rel)):
            review = rec.get("review")
            if not isinstance(review, dict):
                continue
            did, cls, field = _doc(rec.get("doc_id")), _token(rec.get("doc_class")), _token(rec.get("field"))
            ftype = types.get((cls or "", field or ""), "")
            tag = "header not read: " if (did, field) in header_keys else ""
            original = review.get("original")
            if review.get("verdict") in ("correct", "accept_check") and isinstance(original, dict):
                hold("near_gold", did, field, original.get("value"))
                pat = shape(original.get("value"), rec.get("value"), ftype)
                if pat:
                    events.add("near_gold", did, cls, field, tag + pat, rel)
            sup = review.get("supersedes")
            if isinstance(sup, dict) and "value" in sup:
                hold("reviewed", did, field, sup.get("value"))
                pat = shape(sup.get("value"), rec.get("value"), ftype)
                if pat:
                    events.add("reviewed", did, cls, field, tag + pat, rel)

    # near_gold: withdrawals recorded in the catalog manifest, and review rejects in repair rounds
    manifest = inputs.path(f"{CATALOG_DIR}/MANIFEST.json")
    if manifest.is_file():
        for w in json.loads(manifest.read_text(encoding="utf-8")).get("withdrawals", []):
            for cell in w.get("cells", []) if isinstance(w, dict) else []:
                if isinstance(cell, str) and "." in cell:
                    did, field = _doc(cell.split(".", 1)[0]), _token(cell.split(".", 1)[1])
                    events.add("near_gold", did, classes.get(did or ""), field, "rejected by review",
                               f"{CATALOG_DIR}/MANIFEST.json")
    for rel in inputs.glob(ARTIFACT_DIR, "**/*.jsonl"):
        for rec in _read_jsonl(inputs.root / rel):
            if rec.get("verdict") == "reject" and "field" in rec:
                did = _doc(rec.get("doc_id"))
                if did and _token(rec.get("field")):
                    inputs.path(rel)
                    events.add("near_gold", did, cls_of(rec, did), rec["field"], "rejected by review", rel)

    # reviewed: the owner's decisions and the consensus votes
    for rec in _read_jsonl(inputs.path(HUMAN_REVIEWS)):
        if rec.get("decision") in ("use_suggestion", "correct"):
            did = _doc(rec.get("doc_id"))
            pat = shape(rec.get("label_before_review"), rec.get("value"))
            events.add("reviewed", did, classes.get(did or ""), _token(rec.get("field")), pat, HUMAN_REVIEWS)
    for rec in _read_jsonl(inputs.path(CONSENSUS)):
        if rec.get("outcome") == "change":
            did, field = _doc(rec.get("doc_id")), _token(rec.get("field"))
            group = _token(rec.get("policy_group")) or "other"
            origin = held.get((did or "", field or ""), {}).get(_vkey(rec.get("current_value")), "reviewed")
            events.settle(origin, did, cls_of(rec, did), field, f"policy vote: {group}", CONSENSUS)

    # interim: the interim truth audit
    for rec in _read_jsonl(inputs.path(INTERIM_AUDIT)):
        verdict = _token(rec.get("verdict"))
        if verdict in ("wrong", "format_only", "policy"):
            did = _doc(rec.get("doc_id"))
            kind = _token(rec.get("kind"))
            pat = "interim audit: " + (kind or verdict).replace("_", " ")
            if kind == "signing_date_as_effective_date":
                pat = "signing date as effective date"
            events.add("interim", did, cls_of(rec, did), _token(rec.get("field")), pat, INTERIM_AUDIT)

    # staged-cut corrections: hand-read fixes of release truth, attributed to the source that held it
    cells = _release_cells(rows)
    for rec in _read_jsonl(inputs.path(VALIDATION_CORRECTIONS)):
        did, field = _doc(rec.get("doc_id")), _token(rec.get("field"))
        if not (did and field):
            continue
        source, before = cells.get((did, field), ("", ""))
        after = None if rec.get("presence") in ("unlabeled", "documented_absence") else rec.get("value")
        cls = classes.get(did)
        pat = shape(before, after, types.get((cls or "", field), ""))
        if pat and pat not in ("format only", "list format only"):
            origin = _origin_of(source) if source else "hub"
            if origin == "builder_rule":
                pat = f"builder rule overruled: {pat}"
            events.add(origin, did, cls, field, pat, VALIDATION_CORRECTIONS)

    # cross-reference: every review file that names an event's (doc_id, field) is evidence for it
    for rel in CROSS_REFERENCE:
        keys = {(_doc(r.get("doc_id")), _token(r.get("field"))) for r in _read_jsonl(inputs.path(rel))}
        for (origin, did, field, pat), ev in events.by_key.items():
            if (did, field) in keys and origin in ("near_gold", "reviewed", "hub"):
                ev["sources"].add(rel)

    return _aggregate(inputs, events, core, adds, excl, subclasses)


def _aggregate(inputs: Inputs, events: Events, core: dict[str, dict[str, str]],
               adds: dict[tuple[str, str], dict[str, str]], excl: dict[tuple[str, str], set[str]],
               subclasses: dict[str, str]) -> dict[str, Any]:
    groups: dict[tuple[str, str | None, str, str, str], dict[str, Any]] = {}
    non_core: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for (origin, did, field, pat), ev in sorted(events.by_key.items()):
        cls = ev["doc_class"]
        sub = subclasses.get(did)
        in_core = field in core.get(cls, {})
        add_sub = sub if sub and field in adds.get((cls, sub), {}) else None
        if field in core.get(cls, {}) and sub and field in excl.get((cls, sub), set()):
            pat = "outside subclass schema"
            add_sub = sub
        detailed = in_core or add_sub is not None or field == "subclass"
        if not detailed:
            non_core[cls][field] += 1
            continue
        key = (cls, add_sub, field, pat, origin)
        g = groups.setdefault(key, {"docs": set(), "sources": set()})
        g["docs"].add(did)
        g["sources"] |= ev["sources"]

    links = _prose_links(inputs)
    entries = []
    for (cls, sub, field, pat, origin), g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][1] or "",
                                                                                     kv[0][4], kv[0][3])):
        sources = set(g["sources"]) | links.get((cls, field), set())
        rep = repair_for(cls, field, pat, origin)
        ident = hashlib.sha256(f"{cls}|{sub or ''}|{field}|{pat}|{origin}".encode()).hexdigest()[:10]
        entries.append({
            "id": f"ML-{ident}",
            "doc_class": cls,
            "subclass": sub,
            "field": field,
            "pattern": pat,
            "origin": origin,
            "evidence": {"count": len(g["docs"]), "sources": sorted(sources)},
            "in_core_v1": field in core.get(cls, {}) or bool(sub and field in adds.get((cls, sub), {})),
            "workflow_gap": rep["workflow_gap"],
            "repair": rep["repair"],
            "status": rep["status"],
        })
    summary: dict[str, dict[str, int]] = {}
    for e in entries:
        summary.setdefault(e["doc_class"], {o: 0 for o in ORIGINS})[e["origin"]] += e["evidence"]["count"]
    return {
        "schema": SCHEMA,
        "builder": "scripts/mislabel_catalogue.py",
        "core_fields": CORE,
        "inputs": dict(sorted(inputs.read.items())),
        "summary": {"entries": len(entries), "entry_counts_by_class_and_origin": dict(sorted(summary.items()))},
        "entries": entries,
        "non_core_counts": {c: dict(sorted(v.items())) for c, v in sorted(non_core.items())},
        "scoring_hotfixes": _shf(inputs),
    }


def _prose_links(inputs: Inputs) -> dict[tuple[str, str], set[str]]:
    out: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    for rel, anchor, targets in PROSE_LINKS:
        p = inputs.root / rel  # prose: its anchor is checked, its bytes are not pinned
        if p.is_file() and anchor in p.read_text(encoding="utf-8"):
            for t in targets:
                out[t].add(rel)
    return out


def _shf(inputs: Inputs) -> list[dict[str, str]]:
    p = inputs.root / SHF_DOC  # prose: rows are checked by id, the bytes are not pinned
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    rows = []
    for ident, cls, field, convention in SHF_CONVENTIONS:
        if f"| {ident} |" in text:
            rows.append({"id": ident, "doc_class": cls, "field": field, "convention": convention, "source": SHF_DOC})
    return rows


# ---------------------------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------------------------

def render_json(cat: dict[str, Any]) -> str:
    return json.dumps(cat, indent=1, sort_keys=True, ensure_ascii=True) + "\n"


def _cell(s: Any) -> str:
    return str(s).replace("|", "/")


def render_md(cat: dict[str, Any]) -> str:
    entries = cat["entries"]
    lines = [
        "# Mislabel catalogue",
        "",
        "Generated by `scripts/mislabel_catalogue.py` from the review and repair records in this repository; "
        "do not edit by hand (`--check` fails on drift). It lists label failure patterns per class, subclass "
        "and field: the pattern, how many documents it hit, where the wrong label lived (origin), the "
        "workflow part that let it through and its repair. It holds no document text, values or names.",
        "",
        "Every label behind these counts is silver (ADR-0003): a corrected value is a reviewed label, not gold.",
        "Detailed entries cover the bare-bones fields of `config/extraction/core_fields_v1.json` (class core "
        "and subclass add-ons) and the subclass itself, which picks the schema; other fields are counted only.",
        "",
        "## Documents per class and origin (summed over entries)",
        "",
        "| Class | " + " | ".join(ORIGINS) + " |",
        "| --- | " + " | ".join("---:" for _ in ORIGINS) + " |",
    ]
    for cls, by in cat["summary"]["entry_counts_by_class_and_origin"].items():
        lines.append(f"| {cls} | " + " | ".join(str(by.get(o, 0)) for o in ORIGINS) + " |")
    by_status = collections.Counter(e["status"] for e in entries)
    lines += ["", f"{cat['summary']['entries']} entries: {by_status['repaired']} repaired by wording (brief, playbook "
              f"or guide corrections), {by_status['repaired_check']} repaired by a convention check with a planted "
              f"case, {by_status['open']} open. A document can count under several origins and patterns.",
              "", "## Patterns on bare-bones fields", "",
              "| ID | Class | Subclass | Field | Origin | Pattern | Count | Status | Repair |",
              "| --- | --- | --- | --- | --- | --- | ---: | --- | --- |"]
    for e in sorted(entries, key=lambda e: (-e["evidence"]["count"], e["id"])):
        lines.append(" | ".join([
            f"| {e['id']}", e["doc_class"], e["subclass"] or "", f"`{e['field']}`", e["origin"], _cell(e["pattern"]),
            str(e["evidence"]["count"]), e["status"], _cell(e["repair"]),
        ]) + " |")
    open_rows = [e for e in entries if e["status"] == "open"]
    lines += ["", "## Open patterns", ""]
    if open_rows:
        lines += ["| ID | Class | Field | Pattern | Count | Why open |", "| --- | --- | --- | --- | ---: | --- |"]
        for e in sorted(open_rows, key=lambda e: (-e["evidence"]["count"], e["id"])):
            lines.append(f"| {e['id']} | {e['doc_class']} | `{e['field']}` | {_cell(e['pattern'])} | "
                         f"{e['evidence']['count']} | {_cell(e['repair'])} |")
    else:
        lines.append("None.")
    lines += ["", "## Other fields (counts only)", "",
              "Fields outside the bare-bones schema are not labeling targets (owner direction, 2026-12-03).", "",
              "| Class | Field | Events |", "| --- | --- | ---: |"]
    for cls, fields in cat["non_core_counts"].items():
        for field, n in fields.items():
            lines.append(f"| {cls} | `{field}` | {n} |")
    lines += ["", "## Scoring hotfixes behind an unclear convention", "",
              "| Hotfix | Class | Field | Convention |", "| --- | --- | --- | --- |"]
    for r in cat["scoring_hotfixes"]:
        lines.append(f"| {r['id']} | {r['doc_class']} | `{r['field']}` | {r['convention']} |")
    lines += ["", "## Inputs", "", "| File | sha256 |", "| --- | --- |"]
    for rel, sha in cat["inputs"].items():
        lines.append(f"| `{rel}` | `{sha[:12]}` |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(ROOT), help="repository root to read (default: this checkout)")
    ap.add_argument("--out-dir", default=None, help="where to write (default: <root>/reports/labels)")
    ap.add_argument("--check", action="store_true", help="exit 1 when the committed files differ from a rebuild")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    out = Path(args.out_dir) if args.out_dir else root / "reports" / "labels"
    cat = build(root)
    files = {out / Path(OUT_JSON).name: render_json(cat), out / Path(OUT_MD).name: render_md(cat)}
    if args.check:
        stale = [p.name for p, text in files.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
        if stale:
            print("stale: " + ", ".join(stale) + "; run scripts/mislabel_catalogue.py", file=sys.stderr)
            return 1
        print(f"mislabel catalogue current: {cat['summary']['entries']} entries")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for p, text in files.items():
        p.write_text(text, encoding="utf-8")
    by_status = collections.Counter(e["status"] for e in cat["entries"])
    print(f"wrote {len(files)} files: {cat['summary']['entries']} entries "
          f"({', '.join(f'{k} {v}' for k, v in sorted(by_status.items()))})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
