# instrument_kind vocabulary repair (2026-12-01)

Dev-only, in-place review of the corporate `rights_instrument` field `instrument_kind`.

**Rule.** `instrument_kind` is exactly one of the schema's five kinds: `warrant`, `rights plan`,
`preferred stock`, `registration rights` or `specimen stock`, never the document title. The rule
comes from `docs/gold-labels/PASS_BRIEF_TEMPLATE.md`, the `LABELING_GUIDE.md` rights_instrument
row, and the Dojo field description "Kind of instrument: warrant / rights plan / ...".

**Defect.** Batch `corp-subclass-dev-g01-label` wrote the title, sometimes with the kind in
parentheses ("Joinder Agreement to Registration Rights Agreement (registration rights)"). The
independent check pass read the kind (`check.value`). Admission recorded the two passes as
agreeing but kept the label pass's title. Predictions of the kind therefore scored 0.33–0.4.

**Admitted.** 11 `correct` lines (`submissions/instrument-kind-vocab-review.jsonl`), each setting
the value to the check pass's in-vocabulary reading, on the label's own title evidence:

- 9 documents to `registration rights`
- 2 documents to `specimen stock`

Applied with:

```bash
scripts/gold_labels.py review --corpus <pinned corpus ff4ca546> --review <file>
```

`gold_labels.py check` reported `ok`.

**Held, not changed:**

- `DOC-064eb91826ef5b98` (calibration): "unit purchase option". It was already settled by a
  reviewer `correct`, so changing it would need a superseding review.
- `DOC-076807b2c574e2c1` (dev): "unit certificate" (one share, one right, one warrant). No kind
  in the vocabulary fits, so this needs an owner ruling on the vocabulary.
- `DOC-30ce0f05432fc57f` (heldout): never relabelled for tuning.

**Rebuilt after admission, in order:**

1. `gold_labels.py overlay`
2. `sandbox schemas build` and `build_subclass_fields.py`
3. `build_judge_reference_pool.py`
4. the label-repaired release

The release also picks up the 94 correspondence content-type subclass corrections from commit
469bbdc8, which the committed release predated: `subclass_changed` went from 66 to 160.
`values_moved_by_reviewed_precedence` is empty.
