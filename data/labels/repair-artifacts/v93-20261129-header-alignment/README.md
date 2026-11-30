# v93-20261129-header-alignment

Correspondence `sender`, `recipient`, `additional_recipients` and `communication_date` read from the
email header that the Hub branch `correspondence-headers-v9.3` (revision `cb1e8c98`) restores at the
top of each document's text. Before this round those fields on 474 documents still held labels read
from the body: often the quoted or forwarded message, or a documented absence where the text
showed no header. The production slices score the restored text, so those labels now contradicted
what the model sees.

The scripts are kept as evidence and carry no machine paths. They find the repository checkout from
their own location, read the restored headers from `MAILROOM_CORPUS_EDA_DATA` (the
`Mailroom-Corpus-EDA/data` directory), and the pass-B writers read and write under
`HEADER_PASS_B_SCRATCH` (the pass-B scratch directory with `batches/` and `passb/`). `INDEX.json`
holds their current sha256.

## What was admitted

- **Interim overlay.** 972 `original_header` review lines in `data/labels/review/interim_reviews.jsonl`
  (sender 369, recipient 305, communication_date 156, additional_recipients 142), applied with
  `scripts/interim_labels.py review`. The file now holds 2,767 `original_header` lines.
- **Near-gold catalog.** 2,715 near-gold records of the same four fields (from this round and the
  2026-11-18 header review) differed from the reviewed header value. Each now holds that value,
  applied in place with `scripts/gold_labels.py review` and gated on the restored text:
  - 777 records that `decisions.jsonl` had settled: appended to `data/labels/review/decisions_supersede.jsonl`;
  - 1,938 other records: `data/labels/review/header_alignment_near_gold.jsonl` (599 name the earlier review in `supersedes`).
- `scripts/gold_labels.py review` now accepts the restored text for a label read from the v9.3
  text (`text_lineage.same_text`). The gate still locates every quote in the text it is given.
  Quotes are the header lines, or verbatim pieces of them where a whole line passes the gate's
  400-character (name) or 1,500-character (list) cap.

## How values were decided

1. **Queue** (`queue/`): 990 header-field cells on 474 documents queued for a header read, plus 40 control documents whose
   header fields the 2026-11-18 review had already settled.
2. **Pass A** (`pass-a/rule.py`): a deterministic header rule.
3. **Pass B** (`pass-b/`): an independent model read of the header lines only (`BRIEF.md`), six
   batches. Two agents wrote part of their output with a parsing script (`pass-b/scripts/`): batch
   `b02` split every recipient list by script (senders and dates were read by hand), and batch `b04`
   split 25 recipient lists by script. The 68 agreed recipient and additional-recipient cells from
   those lists rest on two parsers agreeing, not on a rule and a read. They still pass the admission
   check below. They are the first candidates for an audit.
4. **Controls.** Pass B matched the reviewed labels on 103 of 111 control cells. The 8 misses were
   format conventions, not wrong people or dates.
5. **Agreement** (`disputes/adjudicate.py`): 845 cells where A and B agree and B was not unsure.
6. **Disputes**: 145 cells, settled by an Opus review (`disputes/REVIEW_BRIEF.md`,
   `review_0.jsonl`, `review_1.jsonl`): 140 took pass B, 1 pass A, 4 the reviewer's own value.
   15 reviewed cells already held the right value.
7. **Admission** (`admission/admit.py`): every line must pass `interim_labels.review_line_problem`,
   which requires each name and date to appear in the quoted header lines and an empty value to
   match an empty header.

## Held out

- **Interim, 3 cells** (`admission/interim-held.json`): a header placeholder (`undisclosed-recipients:;`,
  `(Recipient list suppressed)`) or a duplicate X-To entry. The admission check refuses a null or
  empty value against a header line that names something. These keep their earlier label.
- **Near-gold, 19 cells** (`admission/near-gold-held.json`). Production truth for all of them is the
  interim header label:
  - 12 settled by the 2026-11-18 consensus vote (`consensus_votes.jsonl`): mostly a group addressee
    such as "Market Participants" where the header names a mailbox. As in the 2026-11-18 header
    review (8 such cells), the catalog keeps the vote's value;
  - 3 whose near-gold value rests on an earlier superseding line in `decisions_supersede.jsonl`;
  - 4 mailing lists of more than 200 names: in both overlays, their evidence would pass the
    131,072-character CSV field limit of the release provenance file.

## Effect on the release

`reports/datasets/mailroom-dataset-v9.3-label-repaired/` was rebuilt after the subclass registry and
the judge reference pool. Compared with the previous commit:

- exactly 972 cells moved, all correspondence header fields, all now `interim_reviewed`;
- `values_moved_by_reviewed_precedence` is empty;
- conflicts went from 2,105 to 361 (19 of them on header fields, the held cells above);
- `needs_human` stayed at 23.

Runs that score the v9.3 text (`ff4ca546`, no header) are unchanged in effect: SHF-019 leaves a header label that the text cannot show out of the headline. Its file
fingerprint for `interim_reviews.jsonl` was updated.

`INDEX.json` lists each file's sha256 and whether admission read it. The scripts keep the absolute scratch paths they ran from.

## r3 source-review queue

The production-slice-0100-r3 audit queued two correspondence documents for independent source
review. On the restored text both are settled without a new label:

- `DOC-a27cfb1f32664541`: recipient `Ed Cattigan` and date `2001-11-27` are now header labels in
  both overlays, and the header that states them is the first thing in the text. The sender label
  `Paul` is the sign-off of the top message, and the header names `Paul E. Parrish`.
- `DOC-c01e35fbea564c93`: recipient `Mom` (the first `X-To` entry) and date `2001-06-26` are header
  labels, now visible above the note. The sender label `Cameron` is the sign-off, and the header names
  `Cameron Sellers`. `communication_type` (`press_release`) is derived from the Hub subclass. The
  message forwards a press-release link with a one-line note. That is a subclass question for
  `subclass_corrections.jsonl` (SHF-013), not a header question, so it stays.

A sign-off first name (`Paul`) where the header names the full person occurs in 316 near-gold
sender and recipient cells. They were not relabelled. Dojo's `score_name_field` gives full credit
when every truth token is in the prediction, so a full-name prediction scores 1.0 against them.
