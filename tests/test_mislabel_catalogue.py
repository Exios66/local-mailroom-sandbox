"""The mislabel catalogue: counts from the data, no document text, deterministic, ``--check``.

Synthetic fixtures in ``tmp_path``; the last tests read the committed catalogue.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "mislabel_catalogue.py"

#: planted document text and values: none may reach the catalogue
SECRETS = ("Zebulon Quixote Holdings", "Ottoline Brackwater", "1987-06-05", "Quarry Lane Partners",
           "the zebra clause", "Persephone Marsh")


@pytest.fixture(scope="module")
def mc():
    spec = importlib.util.spec_from_file_location("mislabel_catalogue_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _record(doc: str, field: str, value, original, *, cls: str = "contract", sub: str = "license") -> dict:
    return {"doc_id": doc, "doc_class": cls, "subclass": sub, "field": field, "value": value,
            "status": "near_gold", "evidence": [{"text": f"quoted {SECRETS[4]}", "start": 0, "end": 5}],
            "review": {"verdict": "correct", "note": f"read {SECRETS[5]}",
                       "original": {"value": original, "presence": "populated"}}}


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    core = {"classes": {
        "contract": {"core": {"parties": {"type": "entity_list:name"}, "agreement_date": {"type": "date"}},
                     "subclasses": {"license": {"add": {}, "exclude": []}}},
        "correspondence": {"core": {"sender": {"type": "name"}, "recipient": {"type": "name"}},
                           "subclasses": {"email": {"add": {}, "exclude": []}}},
        "corporate_record": {"core": {"jurisdiction": {"type": "name"}},
                             "subclasses": {"subsidiary_list": {"add": {"subsidiaries": {"type": "entity_list:name"}},
                                                                "exclude": ["jurisdiction"]}}},
    }}
    (tmp_path / "config/extraction").mkdir(parents=True)
    (tmp_path / "config/extraction/core_fields_v1.json").write_text(json.dumps(core), encoding="utf-8")
    a, b, c, d = "DOC-" + "a" * 16, "DOC-" + "b" * 16, "DOC-" + "c" * 16, "DOC-" + "d" * 16
    _jsonl(tmp_path / "data/labels/gold/contract.jsonl", [
        # two documents whose label pass missed a party: one pattern, count 2
        _record(a, "parties", [SECRETS[0], SECRETS[3]], [SECRETS[0]]),
        _record(b, "parties", [SECRETS[0], SECRETS[1]], [SECRETS[1]]),
        # a date the review changed
        _record(a, "agreement_date", "2001-02-03", SECRETS[2]),
        # a non-core field: counted only
        _record(b, "payment_terms", "net 30", f"net 60 {SECRETS[4]}"),
        # an accepted record is not a failure
        {"doc_id": c, "doc_class": "contract", "subclass": "license", "field": "parties", "value": [SECRETS[0]],
         "status": "near_gold", "review": {"verdict": "accept", "note": SECRETS[5]}},
    ])
    _jsonl(tmp_path / "data/labels/gold/corporate_record.jsonl", [
        _record(d, "jurisdiction", None, SECRETS[3], cls="corporate_record", sub="subsidiary_list"),
    ])
    (tmp_path / "data/labels/gold/MANIFEST.json").write_text(
        json.dumps({"withdrawals": [{"cells": [f"{c}.agreement_date"], "reason": SECRETS[5]}]}), encoding="utf-8")
    _jsonl(tmp_path / "data/labels/review/interim_audit.jsonl", [
        {"class": "correspondence", "doc_id": d, "field": "sender", "verdict": "wrong", "kind": "wrong_message",
         "value": [SECRETS[1]], "note": SECRETS[4]},
        # a kind that is not a plain token falls back to the verdict, and is never written
        {"class": "correspondence", "doc_id": c, "field": "recipient", "verdict": "wrong",
         "kind": SECRETS[5], "value": [SECRETS[3]]},
        {"class": "correspondence", "doc_id": b, "field": "recipient", "verdict": "verified", "value": ["x"]},
    ])
    _jsonl(tmp_path / "data/labels/review/subclass_corrections.jsonl", [
        {"doc_id": a, "doc_class": "contract", "hub_subclass": "service", "subclass": "license", "verdict": "correct",
         "evidence": [SECRETS[4]]},
    ])
    _jsonl(tmp_path / "data/labels/review/consensus_votes.jsonl", [
        {"doc_id": d, "doc_class": "correspondence", "field": "recipient", "policy_group": "group",
         "outcome": "change", "chosen_value": SECRETS[1], "current_value": SECRETS[3]},
    ])
    prov = tmp_path / "reports/datasets/mailroom-dataset-v9.3-label-repaired"
    prov.mkdir(parents=True)
    with (prov / "mailroom_dataset_v9.3_label_repaired_label_provenance.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["document_id", "doc_class", "field", "value", "chosen_source", "votes"])
        w.writeheader()
        w.writerow({"document_id": a, "doc_class": "contract", "field": "subclass", "value": "license",
                    "chosen_source": "subclass_review",
                    "votes": json.dumps({"hub_v9.3": "service", "subclass_review": "license"})})
        w.writerow({"document_id": c, "doc_class": "contract", "field": "parties", "value": json.dumps([SECRETS[0]]),
                    "chosen_source": "near_gold_reviewed",
                    "votes": json.dumps({"generated_rule": [SECRETS[0], SECRETS[3]],
                                         "near_gold_reviewed": [SECRETS[0]]})})
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/scoring-hotfixes.md").write_text("| SHF-033 | sandbox | x | y |\n", encoding="utf-8")
    return tmp_path


def _entry(cat, **want):
    hits = [e for e in cat["entries"] if all(e[k] == v for k, v in want.items())]
    assert len(hits) == 1, (want, [(e["field"], e["origin"], e["pattern"]) for e in cat["entries"]])
    return hits[0]


def test_counts_come_from_the_data(mc, repo):
    cat = mc.build(repo)
    assert _entry(cat, field="parties", origin="near_gold", pattern="incomplete list")["evidence"]["count"] == 2
    assert _entry(cat, field="agreement_date", origin="near_gold", pattern="different date chosen")
    assert _entry(cat, field="agreement_date", pattern="rejected by review")["evidence"]["sources"] == [
        "data/labels/gold/MANIFEST.json"]
    hub = _entry(cat, field="subclass", origin="hub")
    assert hub["evidence"]["count"] == 1  # one document, seen in two files
    assert hub["evidence"]["sources"] == [
        "data/labels/review/subclass_corrections.jsonl",
        "reports/datasets/mailroom-dataset-v9.3-label-repaired/mailroom_dataset_v9.3_label_repaired_label_provenance.csv"]
    assert _entry(cat, field="parties", origin="builder_rule")["pattern"] == "builder rule overruled: over-inclusive list"
    assert _entry(cat, field="sender", origin="interim")["pattern"] == "interim audit: wrong message"
    assert _entry(cat, field="recipient", origin="interim")["pattern"] == "interim audit: wrong"
    assert _entry(cat, field="recipient", origin="reviewed")["pattern"] == "policy vote: group"
    juris = _entry(cat, field="jurisdiction")
    assert (juris["subclass"], juris["pattern"]) == ("subsidiary_list", "outside subclass schema")
    assert cat["non_core_counts"] == {"contract": {"payment_terms": 1}}
    assert [(r["id"], r["doc_class"]) for r in cat["scoring_hotfixes"]] == [("SHF-033", "contract"),
                                                                         ("SHF-033", "merger_agreement")]
    assert cat["summary"]["entry_counts_by_class_and_origin"]["contract"]["near_gold"] == 4


def test_no_document_text_or_value_reaches_the_output(mc, repo):
    cat = mc.build(repo)
    out = mc.render_json(cat) + mc.render_md(cat)
    for secret in SECRETS:
        assert secret not in out
        assert secret.lower() not in out.lower()
    # the planted values are really in the inputs, so the check above can fail
    assert SECRETS[0] in (repo / "data/labels/gold/contract.jsonl").read_text(encoding="utf-8")


def test_a_value_in_a_pattern_slot_would_be_caught(mc, repo):
    """Mutation guard: if a raw value leaked into a pattern, the no-text check would see it."""
    cat = mc.build(repo)
    cat["entries"][0]["pattern"] = f"different value chosen ({SECRETS[0]})"
    assert SECRETS[0] in mc.render_json(cat)


def test_build_is_byte_identical_across_runs(mc, repo):
    first = mc.render_json(mc.build(repo)) + mc.render_md(mc.build(repo))
    second = mc.render_json(mc.build(repo)) + mc.render_md(mc.build(repo))
    assert first == second
    assert str(repo) not in first  # no machine path


def test_check_mode(mc, repo, capsys):
    assert mc.main(["--root", str(repo), "--check"]) == 1
    assert mc.main(["--root", str(repo)]) == 0
    assert mc.main(["--root", str(repo), "--check"]) == 0
    md = repo / "reports/labels/mislabel-catalogue.md"
    md.write_text(md.read_text(encoding="utf-8") + "edited\n", encoding="utf-8")
    assert mc.main(["--root", str(repo), "--check"]) == 1
    assert "stale: mislabel-catalogue.md" in capsys.readouterr().err


def test_every_core_entry_has_a_repair_or_an_open_reason(mc, repo):
    for e in mc.build(repo)["entries"]:
        assert e["status"] in ("repaired", "repaired_check", "open")
        assert e["workflow_gap"] and e["repair"]


# ------------------------------------------------------------------------- the committed catalogue

def test_committed_catalogue_is_current(mc):
    """Run scripts/mislabel_catalogue.py and commit both files when the label records change."""
    assert mc.main(["--check"]) == 0


def test_committed_repairs_point_at_real_sections_and_checks(mc):
    cat = json.loads((ROOT / mc.OUT_JSON).read_text(encoding="utf-8"))
    script = (ROOT / "scripts/gold_labels.py").read_text(encoding="utf-8")
    tests = (ROOT / "tests/test_gold_labels_conventions.py").read_text(encoding="utf-8")
    for e in cat["entries"]:
        if e["status"] == "open":
            continue
        pages = re.findall(r"(docs/[\w./-]+\.md)", e["repair"])
        assert pages or "convention flag" in e["repair"], e["id"]
        for page in pages:
            headings = {h.strip() for h in re.findall(r"^#+ (.+)$", (ROOT / page).read_text(encoding="utf-8"), re.M)}
            for section in re.findall(r"'([^']+)'", e["repair"].split(page, 1)[1].split("docs/", 1)[0]):
                if not re.fullmatch(r"[a-z_]+", section):
                    assert section in headings, (e["id"], page, section)
        if e["status"] == "repaired_check":
            for check in re.findall(r"'([a-z_]+)'", e["repair"]):
                assert f'"{check}"' in script and check in tests, (e["id"], check)


# ------------------------------------------------- one origin per document-field correction

def _vote(doc: str, cls: str, field: str, group: str, current, chosen) -> dict:
    return {"doc_id": doc, "doc_class": cls, "field": field, "policy_group": group, "outcome": "change",
            "current_value": current, "chosen_value": chosen, "agreement": "unanimous", "votes": {}}


def test_a_vote_that_overturned_a_hub_value_counts_once_under_hub(mc, repo):
    """A consensus vote that settled an interim review's Hub correction is not an overturned review."""
    e = "DOC-" + "e" * 16
    core_path = repo / "config/extraction/core_fields_v1.json"
    core = json.loads(core_path.read_text(encoding="utf-8"))
    core["classes"]["corporate_record"]["core"]["entity_name"] = {"type": "name"}
    core_path.write_text(json.dumps(core), encoding="utf-8")
    _jsonl(repo / "data/labels/review/interim_reviews.jsonl", [
        {"doc_id": e, "doc_class": "corporate_record", "field": "entity_name", "status": "correction",
         "basis": "review_read_record", "hub_value": SECRETS[0], "value": SECRETS[3]}])
    votes = repo / "data/labels/review/consensus_votes.jsonl"
    with votes.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(_vote(e, "corporate_record", "entity_name", "entity", SECRETS[0], SECRETS[3])) + "\n")
    cat = mc.build(repo)
    hits = [x for x in cat["entries"] if x["field"] == "entity_name"]
    assert [(x["origin"], x["pattern"], x["evidence"]["count"]) for x in hits] == [("hub", "policy vote: entity", 1)]
    assert {"data/labels/review/interim_reviews.jsonl", "data/labels/review/consensus_votes.jsonl"} <= set(
        hits[0]["evidence"]["sources"])
    assert cat["summary"]["entry_counts_by_class_and_origin"]["corporate_record"]["reviewed"] == 0


def test_a_vote_that_overturned_a_label_pass_counts_once_under_near_gold(mc, repo):
    """The vote that corrected a near-gold pass value replaces that cell's shape, not adds a review."""
    a = "DOC-" + "a" * 16
    votes = repo / "data/labels/review/consensus_votes.jsonl"
    with votes.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(_vote(a, "contract", "parties", "printed", [SECRETS[0]], [SECRETS[0], SECRETS[3]])) + "\n")
    cat = mc.build(repo)
    parties = sorted((x["origin"], x["pattern"], x["evidence"]["count"]) for x in cat["entries"]
                     if x["field"] == "parties")
    assert parties == [("builder_rule", "builder rule overruled: over-inclusive list", 1),
                       ("near_gold", "incomplete list", 1), ("near_gold", "policy vote: printed", 1)]
    # a vote whose wrong value no layer holds stays an overturned review
    assert _entry(cat, field="recipient", origin="reviewed")["pattern"] == "policy vote: group"


def test_summary_heading_says_it_sums_document_hits(mc, repo):
    """The summary adds per-entry document counts, so one document can be hit more than once."""
    md = mc.render_md(mc.build(repo))
    assert "## Document hits per class and origin (summed over entries)" in md
    assert "## Documents per class" not in md


def test_recipient_repair_names_no_non_core_field(mc):
    """additional_recipients is outside the bare-bones schema: a repair does not send values there."""
    for key, rep in mc.REPAIRS.items():
        assert "additional_recipients" not in rep["repair"], key
