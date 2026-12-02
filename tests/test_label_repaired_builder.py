"""Fixture regressions for the v9.3 label-repaired CSV builder (no Hub pull)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from mailroom_sandbox.paths import repo_root

_BUILDER = repo_root() / "reports/datasets/mailroom-dataset-v9.3-label-repaired/build_label_repaired.py"
_SPEC = importlib.util.spec_from_file_location("label_repaired_builder", _BUILDER)
blr = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(blr)


def test_amount_canon_keeps_distinct_magnitudes():
    ten = blr.canon("contract_value", "$10")
    hundred = blr.canon("contract_value", "$100")
    ten_cents = blr.canon("termination_fee", "$10.00")
    assert ten != hundred
    assert ten == ten_cents
    assert ten == blr.canon("per_share_cash_amount", "USD 10")


def test_duplicate_keepers_prefer_reviewed_subclass():
    rows = [
        {"id": "DOC-uncorrected", "content_sha256": "aaa", "doc_text": "same"},
        {"id": "DOC-reviewed", "content_sha256": "aaa", "doc_text": "same"},
    ]
    meta = {
        "DOC-uncorrected": {"normalized_text_sha256": "norm"},
        "DOC-reviewed": {"normalized_text_sha256": "norm"},
    }
    corrections = {"DOC-reviewed": {"subclass": "charter_amendment"}}
    keepers = blr.duplicate_keepers(rows, meta, corrections)
    assert keepers["DOC-reviewed"] == "DOC-reviewed"
    assert keepers["DOC-uncorrected"] == "DOC-reviewed"


def test_duplicate_keepers_reject_conflicting_reviews():
    rows = [
        {"id": "A", "content_sha256": "x", "doc_text": "t"},
        {"id": "B", "content_sha256": "x", "doc_text": "t"},
    ]
    meta = {"A": {}, "B": {}}
    corrections = {"A": {"subclass": "charter_amendment"}, "B": {"subclass": "board_resolution"}}
    with pytest.raises(ValueError, match="conflicting reviewed subclasses"):
        blr.duplicate_keepers(rows, meta, corrections)


def test_missing_expiration_annotation_is_not_absence():
    assert blr._cuad_expiration([]) is False
    assert blr._cuad_expiration(["   "]) is False
    assert blr._cuad_expiration(["The term expires on 2027-06-30."]) == "2027-06-30"
    assert blr._cuad_expiration(["perpetual agreement with no calendar end"]) is False
    # Start-date-only span text must not become a documented-absence ballot.
    assert blr._cuad_expiration(
        ["The term of this Agreement shall commence on January 10th, 2020."]
    ) is False
    # "end" inside Vendor must not act as an end cue.
    assert blr._cuad_expiration(
        ["Vendor shall commence services on March 1, 2020."]
    ) is False


def test_signers_read_every_signer_of_a_signature_block():
    # Two-column blocks put both signers on one line; the left one used to be dropped.
    two_column = "PCOMED, LLC\n\nBy: /s/ Brian Larkin By: /s/ Steve Jacobs\n\nName: Brian Larkin Name: Steve Jacobs\n"
    assert blr._signers(two_column) == ["Brian Larkin", "Steve Jacobs"]
    inline = "Group, Inc. By: /s/Edward Jankowski Name: Edward Jankowski Title: Calm.com, Inc. By: /s/ Michael Acton Smith\n\n18"
    assert blr._signers(inline) == ["Edward Jankowski", "Michael Acton Smith"]
    spaced = "By:   /s/ Paul T. Danola   By:   /s/ Jos\u00e9 Rafael Fern\u00e1ndez\n\nName:"
    assert blr._signers(spaced) == ["Paul T. Danola", "Jos\u00e9 Rafael Fern\u00e1ndez"]
    assert blr._signers("By: /s/ James R. Geschke\n\nName: James R. Geschke\n") == ["James R. Geschke"]
    # A witness signs no "By:" line and is not a signatory (LABELING_GUIDE, contract signatories).
    assert blr._signers("WITNESS: /s/ Jane Roe\nBy: /s/ John Doe\n") == ["John Doe"]
    # A rule line after the name, or a capacity or an unreadable mark in place of a name, is no signer.
    assert blr._signers("By: /s/ Scott Clyde ------------------------\nBy: /s/ Signature Illegible\n"
                        "By: /s/ Agent and Attorney-in-Fact\n") == ["Scott Clyde"]


def test_a_contract_signer_is_read_before_any_appended_instrument():
    # Owner ruling 2026-12-01: someone who signs only an appended guaranty, acknowledgment, consent or
    # joinder has not signed the agreement.
    text = ("IN WITNESS WHEREOF, the parties have executed this Agreement.\n\nTPC\n\nBy: /s/ Brian Hochman\n\n"
            "                    GUARANTY\n\n    I, Brett Ogle, acknowledge the foregoing Agreement.\n\nBy: /s/ Brett Ogle\n")
    assert blr._signers(blr._executed_part(text)) == ["Brian Hochman"]
    borrowers = text.replace("GUARANTY", "ACKNOWLEDGMENT OF BORROWERS")
    assert blr._signers(blr._executed_part(borrowers)) == ["Brian Hochman"]
    # a party's acceptance on the agreement's own signature page is not an appended instrument
    accepted = text.replace("                    GUARANTY\n", "Agreed and Accepted:\n")
    assert blr._signers(blr._executed_part(accepted)) == ["Brian Hochman", "Brett Ogle"]
    # a heading before the execution block, or one in running text, is not a cut
    assert blr._executed_part("GUARANTY\n\nterms\n" + text.split("GUARANTY")[0]) == "GUARANTY\n\nterms\n" + text.split("GUARANTY")[0]
    assert blr._executed_part("no execution block\nGUARANTY\nBy: /s/ Brett Ogle\n").endswith("Brett Ogle\n")


@pytest.mark.parametrize(("span", "term", "renewal"), [
    ('Unless earlier terminated as provided herein, this Agreement continues in effect for an initial term of seven (7) '
     'years ("Initial Term") and will automatically renew for one or more annual periods after the Initial Term unless '
     'either party gives notice of non-renewal at least one hundred eighty (180) days prior to the beginning of any '
     'Renewal Term.',
     'Unless earlier terminated as provided herein, this Agreement continues in effect for an initial term of seven (7) '
     'years ("Initial Term")',
     'will automatically renew for one or more annual periods after the Initial Term unless either party gives notice of '
     'non-renewal at least one hundred eighty (180) days prior to the beginning of any Renewal Term.'),
    ("the initial term of this Agreement shall be three (3) years from the Effective Date and shall thereafter be "
     "automatically renewed for subsequent one (1) year periods unless either party objects.",
     "the initial term of this Agreement shall be three (3) years from the Effective Date",
     "shall thereafter be automatically renewed for subsequent one (1) year periods unless either party objects."),
    ("This Agreement shall be for an initial term of five (5) years, and unless earlier terminated in accordance with "
     "this Agreement, shall automatically renew for an additional term of five (5) years thereafter.",
     "This Agreement shall be for an initial term of five (5) years",
     "unless earlier terminated in accordance with this Agreement, shall automatically renew for an additional term of "
     "five (5) years thereafter."),
    ("The term of this Agreement shall be two (2) years from the Effective Date with automatic annual renewals "
     "thereafter provided neither party gives notice.",
     "The term of this Agreement shall be two (2) years from the Effective Date",
     "automatic annual renewals thereafter provided neither party gives notice."),
    ("this Agreement shall remain in force for an Initial Period of 1 year, which may be renewed by mutual consent.",
     "this Agreement shall remain in force for an Initial Period of 1 year", "may be renewed by mutual consent."),
    ("Term: twelve (12) months from the date of the Agreement which term shall automatically renew for an additional "
     "twelve (12) months.", "Term: twelve (12) months from the date of the Agreement",
     "shall automatically renew for an additional twelve (12) months."),
    ("This Agreement shall be effective for five (5) years; provided, however, that this Agreement will renew "
     "automatically for successive terms of one (1) year.", "This Agreement shall be effective for five (5) years",
     "will renew automatically for successive terms of one (1) year."),
    ("The initial term is five (5) years. Thereafter this Agreement renews for one (1) year terms.",
     "The initial term is five (5) years.", "Thereafter this Agreement renews for one (1) year terms."),
])
def test_a_term_and_renewal_span_splits_at_the_renewal(span, term, renewal):
    assert blr._split_term_and_renewal(span) == (term, renewal)


@pytest.mark.parametrize("span", [
    "This Agreement shall remain in effect for five (5) years from the Effective Date.",
    "This Agreement may be renewed by mutual written agreement of the parties.",
    # a continuation that is not a renewal clause stays whole
    "shall continue for an initial term of one (1) years (Initial Term) and indefinitely after that until terminated",
])
def test_a_span_without_both_parts_is_kept_whole(span):
    assert blr._split_term_and_renewal(span) == (span, None)


def test_cuad_term_and_renewal_fields_take_their_own_part_and_drop_fragments():
    span = ("This Agreement shall have an initial term of one (1) year from the date first above written, and shall "
            "thereafter automatically renew for successive two (2) year periods.")
    out: dict = {}
    blr._generated_contract_cuad(out, cuad={}, spans={"Expiration Date": [span], "Renewal Term": [span]})
    assert out["term_length"][1] == "This Agreement shall have an initial term of one (1) year from the date first above written"
    assert out["renewal_terms"][1] == "shall thereafter automatically renew for successive two (2) year periods."
    out = {}
    blr._generated_contract_cuad(out, cuad={}, spans={"Renewal Term": ["initial term."]})
    assert "renewal_terms" not in out  # a fragment is no label, not an absence
    assert out["term_length"][1] is None  # no Expiration Date clause at all is an absence


def test_date_value_skips_event_defined_spans():
    assert blr._date_value("[___], 2020") is None
    assert blr._date_value("March 1, 2020") == "2020-03-01"
    assert blr._date_value(
        "the date on which this Agreement is signed by both parties"
    ) is False


def test_expected_cache_digest_is_pinned():
    assert len(blr.EXPECTED_CACHE_SHA256) == 64
    assert blr.EXPECTED_CACHE_SHA256 == (
        "8a5f0ce26067cef4fa958f5aa53035d6dbd63d0eba9455b3c1f8b5ab509ad45f"
    )
    assert blr.PINNED_HUB_INPUT_SHA256[
        f"data/cache/Lucius-Morningstar__mailroom-dataset__{blr.REVISION[:12]}/ground_truth_all.jsonl"
    ] == blr.EXPECTED_CACHE_SHA256
    assert len(blr.PINNED_HUB_INPUT_SHA256) == 3
    for digest in blr.PINNED_HUB_INPUT_SHA256.values():
        assert len(digest) == 64


def test_require_pinned_rejects_tampered_hub_bytes():
    snap = blr.InputSnapshot()
    snap.hashes = dict(blr.PINNED_HUB_INPUT_SHA256)
    snap.require_pinned(blr.PINNED_HUB_INPUT_SHA256)
    bad = dict(snap.hashes)
    key = next(iter(bad))
    bad[key] = "0" * 64
    snap.hashes = bad
    with pytest.raises(ValueError, match="digest mismatch"):
        snap.require_pinned(blr.PINNED_HUB_INPUT_SHA256)


def test_notice_span_compatible_rejects_reversed_threshold():
    least = blr.canon("termination_notice_period", "at least 30 days' notice")
    most = blr.canon("termination_notice_period", "at most 30 days' notice")
    assert not blr.span_compatible(least, most, field="termination_notice_period")
    same = blr.canon("termination_notice_period", "written notice of at least 30 days")
    assert blr.span_compatible(least, same, field="termination_notice_period")


def test_vote_normalizes_selected_date_for_output():
    result = blr.vote(
        "expiration_date",
        [{"source": "hub_v9.3", "value": "July 4, 2025"}],
    )
    assert result["value"] == "2025-07-04"
    assert result["votes"]["hub_v9.3"] == "July 4, 2025"


def test_build_refuses_existing_output(tmp_path: Path):
    existing = tmp_path / "generation"
    existing.mkdir()
    with pytest.raises(FileExistsError, match="output exists"):
        blr.build(existing)


def test_jsonl_split_keeps_unicode_line_separators_inside_records():
    raw = json.dumps({"id": "DOC-1", "doc_text": "line\u2028with\u2029separators"}, ensure_ascii=False) + "\n"
    rows = [json.loads(line) for line in raw.split("\n") if line.strip()]
    assert rows[0]["doc_text"] == "line\u2028with\u2029separators"
    with pytest.raises(json.JSONDecodeError):
        [json.loads(line) for line in raw.splitlines() if line.strip()]
    src = Path(blr.__file__).read_text(encoding="utf-8")
    body = src.split("def jsonl", 1)[1].split("\ndef ", 1)[0]
    assert '.split("\\n")' in body
    assert "decode(\"utf-8\").splitlines()" not in body


def test_a_near_gold_label_beats_the_hub_and_its_derived_votes():
    # The Hub value echoed by a Hub-derived and a generated source weighs 6.0 against 2.0, but
    # a label read and checked against the document is truth over the Hub.
    ballots = [
        {"source": "hub_v9.3", "value": "Acme Corp"},
        {"source": "interim_derived", "value": "Acme Corp"},
        {"source": "generated_derived", "value": "Acme Corp"},
        {"source": "near_gold_two_pass", "value": "Acme Holdings, Inc."},
    ]
    out = blr.vote("trustee", ballots)
    assert out["value"] == "Acme Holdings, Inc."
    assert out["chosen_source"] == "near_gold_two_pass"
    assert out["rule"] == "reviewed_over_hub"
    assert out["votes"]["hub_v9.3"] == "Acme Corp"  # the replaced Hub value stays on record
    assert out["needs_human"] is False
    assert out["moved_by_precedence"] is True


def test_reviewed_labels_still_rank_among_themselves():
    # The reviewed original header outranks a near-gold reading of the stripped text.
    ballots = [
        {"source": "interim_reviewed", "value": "Jeff Dasovich"},
        {"source": "near_gold_two_pass", "value": "jd"},
        {"source": "hub_v9.3", "value": "jd"},
    ]
    assert blr.vote("sender", ballots)["chosen_source"] == "interim_reviewed"


def test_independent_evidence_still_counts_against_a_reviewed_label():
    # A CUAD annotator's span and a verbatim rule match are not Hub echoes; only the Hub's own
    # weight is set aside. Losing a reviewed label that way is queued for a human.
    ballots = [
        {"source": "hub_v9.3", "value": "2005-12-21"},
        {"source": "cuad_span", "value": "2005-12-21"},
        {"source": "generated_rule", "value": "2005-12-21"},
        {"source": "near_gold_two_pass", "value": "2006-01-04"},
    ]
    out = blr.vote("agreement_date", ballots)
    assert out["value"] == "2005-12-21"
    assert out["needs_human"] is True
    assert out["moved_by_precedence"] is False


def test_a_reviewed_absence_over_a_populated_value_is_queued_for_a_human():
    ballots = [{"source": "hub_v9.3", "value": "ACME INC"}, {"source": "interim_reviewed", "value": None}]
    out = blr.vote("entity_name", ballots)
    assert (out["value"], out["presence"]) == (None, "documented_absence")
    assert out["needs_human"] is True


def test_the_committed_summary_records_what_the_precedence_moved():
    summary = json.loads((_BUILDER.parent / "mailroom_dataset_v9.3_label_repaired_summary.json").read_text(encoding="utf-8"))
    assert summary["values_moved_by_reviewed_precedence"] == {}


def test_without_a_reviewed_label_the_weighted_vote_is_unchanged():
    ballots = [{"source": "hub_v9.3", "value": "A"}, {"source": "generated_rule", "value": "B"}]
    out = blr.vote("trustee", ballots)
    assert (out["value"], out["rule"]) == ("A", "weighted_vote")


def test_corporate_subclasses_target_their_salient_fields():
    # Without a target cell a near-gold subclass label never reaches the release, nor the staged
    # overlay production scores against (rc.10 carried none of them).
    fields = blr.subclass_fields(blr.InputSnapshot())
    reg = json.loads(blr.SUBCLASS_REGISTRY.read_text(encoding="utf-8"))["classes"]["corporate_record"]["subclasses"]
    assert set(fields) == {"corporate_record"}
    assert fields["corporate_record"]["indenture"] == reg["indenture"]["salient"]
    assert "trustee" in fields["corporate_record"]["indenture"]
    assert all(fields["corporate_record"].values())


def test_sandbox_schema_extensions_become_class_targets_after_their_anchor():
    # Merger agreement_date is not in the vendored schema; the registry marks it
    # sandbox_extension on every subclass, and the release targets it after signatories.
    ext = blr.extension_fields(blr.InputSnapshot())
    assert ext == {"merger_agreement": {"agreement_date": "signatories"}}
    plain = blr.class_fields()
    fields = blr.class_fields(ext)
    assert "agreement_date" not in plain["merger_agreement"]
    merger = fields["merger_agreement"]
    assert merger.index("agreement_date") == merger.index("signatories") + 1
    assert merger.count("agreement_date") == 1
    assert [f for f in merger if f != "agreement_date"] == plain["merger_agreement"]
    assert {c: v for c, v in fields.items() if c != "merger_agreement"} == {
        c: v for c, v in plain.items() if c != "merger_agreement"
    }


def test_an_extension_with_an_unknown_anchor_is_appended():
    fields = blr.class_fields({"merger_agreement": {"x_extension": "no_such_field"}})
    assert fields["merger_agreement"][-1] == "x_extension"


def test_the_committed_release_holds_the_merger_agreement_date_labels():
    import csv

    path = _BUILDER.parent / "mailroom_dataset_v9.3_label_repaired_label_provenance.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["field"] == "agreement_date" and r["doc_class"] == "merger_agreement"]
    assert len(rows) == 152
    populated = [r for r in rows if r["presence"] == "populated"]
    assert len(populated) == 43
    assert {r["chosen_source"] for r in populated} == {"near_gold_two_pass"}


def test_the_committed_release_holds_the_subclass_labels():
    import csv

    path = _BUILDER.parent / "mailroom_dataset_v9.3_label_repaired_label_provenance.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        sources = {(r["field"], r["chosen_source"]) for r in csv.DictReader(fh) if r["doc_class"] == "corporate_record"}
    assert ("trustee", "near_gold_two_pass") in sources
    assert ("authorized_capital", "near_gold_two_pass") in sources


def test_the_committed_summary_hashes_the_committed_inputs():
    """Every repository file the committed release records hashes to its committed bytes.

    The release reads the subclass registry, so rebuilding the registry after the release leaves
    the release pinned to bytes no commit holds. Rebuild order: overlay, registry, then release.
    """
    import hashlib

    summary = json.loads((_BUILDER.parent / "mailroom_dataset_v9.3_label_repaired_summary.json").read_text(encoding="utf-8"))
    root = repo_root()
    stale = {
        rel: digest
        for rel, digest in summary["inputs_sha256"].items()
        if (root / rel).is_file() and hashlib.sha256((root / rel).read_bytes()).hexdigest() != digest
    }
    assert not stale, f"release summary pins stale input bytes (rebuild the release last): {sorted(stale)}"


def test_label_notes_reach_the_document_row():
    # A reviewer's note on a possible label mistake is carried on the release's document row.
    import csv

    csv.field_size_limit(10**9)
    notes: dict[str, dict[str, str]] = {}
    for line in (repo_root() / "data/labels/review/label_notes.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            notes.setdefault(r["doc_id"], {})[r["field"]] = r["note"]
    assert notes, "label_notes.jsonl is empty"
    path = _BUILDER.parent / "mailroom_dataset_v9.3_label_repaired.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        rows = {r["document_id"]: r["label_notes"] for r in csv.DictReader(fh)}
    assert {d: json.loads(v) for d, v in rows.items() if v} == notes
