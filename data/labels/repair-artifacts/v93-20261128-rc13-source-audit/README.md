# rc.13 source audit before the stage (2026-11-28)

Before `9.3.1-rc.13` was staged, every truth label in the gold catalog was checked against the
document text it came from ([`source_audit.py`](source_audit.py), read-only, corpus pinned at Hub
revision `ff4ca546d4346991628c2616ae014afc15e9fe04`). For each of the 12,109 `near_gold` labels:

- the corpus holds the label's document, and its text hashes to the label's `doc_sha`;
- every evidence quote equals the text at its stored offsets;
- the label re-passes the admission gate (`validate_submission`) from its stored value, quotes and
  absence reason alone, so its value is supported by quotes taken from the text.

The script also checks that every overlay label equals the catalog record it was exported from.

## Result

All hashes and offsets matched, and the overlay matched the catalog (12,109 labels). One label
failed the gate replay:

- **`DOC-086c3904d0d42e6b` `signatories`** (a corporate rights instrument). The value is right: the
  signature page prints "/s/ Jacques L. Wiener" with the name "Jacques L. Wiener, III" beneath it.
  But no quote held the printed name with its suffix, and the gate needs a quote for each listed
  name.
  - **Fix:** a reviewed correction keeps the value and adds the printed name as a quote. It
    supersedes the earlier accept, so it is the last line of
    [`data/labels/review/decisions_supersede.jsonl`](../../review/decisions_supersede.jsonl), where
    every superseding review of a corporate or correspondence label lives. It was applied with
    `gold_labels.py review`.
  - **Release:** the rebuild changes only that cell's evidence; no value changes.

The script's first run also flagged 876 correspondence `urgency` labels. They were not faults. A
"routine" urgency has no quote by design, because it rests on the absence of any deadline or
pressure and carries that reason instead. Once the script passed the reason to the gate, all 876
passed.

After the fix, all 12,109 labels pass all three checks.

```bash
.venv/bin/python data/labels/repair-artifacts/v93-20261128-rc13-source-audit/source_audit.py <pinned corpus dir>
# the new last line of data/labels/review/decisions_supersede.jsonl, alone in a file of that name
scripts/gold_labels.py review --corpus <pinned corpus dir> --review <dir>/decisions_supersede.jsonl
```

These are machine near-gold labels, not human gold. The review names its reviewer (`claude-opus`,
role `review`).
