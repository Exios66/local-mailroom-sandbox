# v93-20261201-rc17-dev25-disputes

A **dispute record** on the dev split, with no label change and no labeling round. A field-lift trace over
the five rc17 dev25 pipeline runs (`rb1-r13b-dev25-rc17-cmp-*`) found cells that score under 1.0 in
every run where the model's answer follows the [labeling guide](../../../../docs/gold-labels/LABELING_GUIDE.md)
and the staged truth (`9.3.1-rc.17`) does not. Each was checked against the document text before it was
filed. `INDEX.json` records the cut manifest, guide and queue hashes; `consumed_by` stays null until a
round reviews these cells.

## Open disputes (`queue/targets.jsonl`)

| Document | Field | Truth now (source) | Guide rule broken | Suggested |
| --- | --- | --- | --- | --- |
| `DOC-192ea3aa38d315de` | `sender` | `Aftab` (near_gold_two_pass, unanimous) | header display name, first-last order (`X-From: Saleem, Aftab`) | `Aftab Saleem` |
| `DOC-a27cfb1f32664541` | `sender` | `Paul` (near_gold_reviewed) | header display name, first-last order (`X-From: Parrish, Paul E.`) | `Paul E. Parrish` |
| `DOC-2ca896ed90170095` | `term_length` | whole 4.1 clause (generated_derived) | the initial term only, not renewal or termination language | the commencement and expiry span |
| `DOC-84f09002a69dc376` | `term_length` | whole 4.1 sentence (generated_derived) | the initial term only | the commencement and end span |
| `DOC-39aa396025b48de0` | `renewal_terms` | 15.1 with the initial term (generated_derived) | the renewal mechanism and period only | the auto-renewal clause |
| `DOC-245be46fde113498` | `parties` | signature-block lines with address and affiliation (generated_derived) | full legal name as written (borderline) | `Ares Trading SA`, `Merck Serono SA`, `Merck KGaA` |

Both `sender` labels also carry evidence offsets that point at unrelated text (`'om, dianne.s'`, `'e-ma'`),
which suggests they were read before the 2026-11-29 header restoration and missed by
[the header alignment](../v93-20261129-header-alignment/README.md). A wider check is worth running:
near-gold `sender` values that are a single token while the restored `X-From` gives a full name.

## Checked and not disputed

- `DOC-5fc24327995cd03d` `parties` (`Cargill, Incorporated`, `Bioamber S.A.S.`): the label follows the guide.
  The model adds "through its Bio Technology Development Center", so that cell is a model error.
- Correspondence `communication_type`: held for the owner's convention decision (carrier versus content
  type; 557 of the 1,000 rc.17 overlay labels are `email`). Not filed here.

## Next step

A reviewer (a different model family when possible) reads the source around each cell and writes
`accept`, `reject` or `correct` lines for `scripts/gold_labels.py review`; then admission, overlay and a
new staged cut as in the [playbook](../../../../docs/gold-labels/NEAR_GOLD_PLAYBOOK.md). Until then the
rc.17 truth is unchanged and these cells keep scoring as they do.
