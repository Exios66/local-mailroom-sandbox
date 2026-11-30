# v93-20261129-correspondence-intent

Correspondence `intent` on the dev and calibration splits, settled by two independent reads and a
review. Most Hub `intent` values on correspondence come from a zero-shot model or a heuristic, and on
the production slices the extraction gate and the scorer read many of them as wrong: correspondence
archived below 0.90 on 21 of 22 documents of `production-slice-0100-r3`. This round re-reads the
purpose of each queued message against the eight intent definitions the extraction model, the gate
and the scorer use. Heldout and pool documents were not read.

## What was admitted

- **Interim overlay.** 135 `intent` `correction` lines (basis `review_read_message`) in
  `data/labels/review/interim_reviews.jsonl` (calibration 86, dev 50), applied with
  `scripts/interim_labels.py review`. Hub sources replaced: `llm_zero_shot` 100, `heuristic` 19,
  `aeslc_join` 16. The largest move is `update` to `notice` (24: announcements to a group).
- **Controls.** 6 earlier `intent` review lines were overturned and removed: 5 now take the Hub value
  again, 1 takes the round's value (it is among the 135). The file now holds 184 correspondence `intent`
  corrections.
- `scripts/interim_labels.py check`: `interim labels: OK`.

## How values were decided

1. **Queue** (`queue/build_targets.py`, `queue/targets.jsonl`): 557 correspondence documents of dev and
   calibration, with the Hub value, its source and any earlier reviewed value. The read text is the
   restored-header text (`correspondence-headers-v9.3`, `cb1e8c98`); labels attach to the v9.3 rows.
   This follows the header-alignment round (`v93-20261129-header-alignment`): the staged cut binds
   labels to the v9.3 base rows, and `text_lineage.same_text` carries them to the restored text the
   production slices score. The lineage is one-way by design, so a run that scores the v9.3 text
   (`ff4ca546`, no header) with this round's labels may score an `intent` the reader took partly from
   a header line (`Subject:`) that text lacks. Score intent from this round on the restored text.
2. **Pass A and pass B** (`pass-a/`, `pass-b/`): two independent model reads with the same brief
   (`BRIEF.md`), different batch orders and groupings. Each gives one label, a verbatim quote, and
   `unsure` / `alternative`.
3. **Review** (`disputes/`): 235 documents went to a reviewer (`REVIEW_BRIEF.md`, three batches
   `r1`-`r3`, candidates shuffled and unattributed): every dispute between A and B, every agreement that
   differs from the Hub (a proposed correction), and every earlier reviewed label the passes contradict
   (`review_reasons.json`). Every review line was checked: one line per index entry, a valid label, a
   confidence, and a quote found in the text.
4. **Admission** (`admission/finalize.py`): a correction is admitted when at least two of the three
   readers agree on it and the review is high confidence, or all three agree. The Hub value is kept when
   the review picks it (34). Held, so the Hub value stays (`admission/held.jsonl`, 60):
   - 37 disputes the review settled at low confidence without all three agreeing;
   - 14 whose Hub value is a manual label;
   - 9 where the review picked a third label that neither pass gave.
   One admitted line (`DOC-8b2faa98b4a7755f`) was removed after `finalize.py` ran: it repeated the
   earlier reviewed value the file already held.

## Effect on the derived files

Rebuilt in order: `sandbox schemas build`, `scripts/build_subclass_fields.py`,
`scripts/build_judge_reference_pool.py`, then the label-repaired release.

- Release: exactly 140 `intent` cells moved (135 corrections, 5 controls back to the Hub value);
  `interim_reviewed` 2,866 to 2,995; conflicts resolved 361 to 487; `values_moved_by_reviewed_precedence`
  is empty; `needs_human` stayed at 23.
- SHF-019 reads only the `original_header` lines of `interim_reviews.jsonl`. Those 2,767 lines are
  byte-identical to before, so its file fingerprint was updated without a behaviour change.

`INDEX.json` lists each file's sha256 and whether admission read it, and the sha256 of each output.
Document text is not archived. The scripts keep the absolute scratch paths they ran from.
