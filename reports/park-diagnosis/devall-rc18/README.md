# Why documents are parked or misarchived: root causes from the judge's own requests (devall, rc.18)

This readout covers every parked or misarchived document in the three devall rc.18 pipeline arms
(`rb1-r13b-devall-rc18-at-base`, `-at-ff`, `-at-ff-fl85c90`). Each arm ran the 78 rc.17-labelled dev
documents, under the production configuration and the calibrated jev reviewer. The arms are rescored
offline under the scorer of `jjb-staging` at `9e2c4447` (SHF-031 free-text facts, SHF-032 amended
provisions), with the labels unchanged. Analysis date: 2026-12-01.

For each document, `scripts/park_diagnosis.py` grades what the judge asked for against the labels:
- every field the judge named in its findings and its HF-061 flags;
- each graded as wrong by the labels, right by the labels, or not scored by any label.

It then assigns one root cause (`src/mailroom_sandbox/park_diagnosis.py` lists the codes). Counts are
pooled over the three arms, which are 117 document-runs: the same document in two arms counts twice.

## Executive summary

- **34 of 91 parks were avoidable, and 33 of those were judge false alarms.** In those, the judge parked an extraction the labels score at 0.9 or more.
- **The judge's field requests are mostly not about real errors.**
  - Of the 408 fields it named, only 54 (13%) are wrong by the labels.
  - 144 (35%) are right by the labels.
  - 210 (51%) are fields no label scores, so half of its reasons for parking cannot be checked at all.
- **The judge also misses most real errors.** Of 251 fields below 0.9 on these documents, it named 54.
- **Every root cause found is a definition or label mismatch, not a reading failure.** Each is specific to a class and fixable:

| Rank | Root cause | Class | Exposure (pooled) | Lever |
| --- | --- | --- | --- | --- |
| 1 | The judge's field contract defines `record_type` and `intent` as formation-only. The labels and the specialist prompt derive both from the subclass (for example, `charter_amendment` gives `articles_of_incorporation` / `entity_formation`, and `board_resolution` and `indenture` give `other`). | Corporate record | All 14 corporate false alarms name `record_type` or `intent`. 22 of 23 `record_type` complaints are right by the labels. `intent` is named 22 times and no label scores it. | Put the subclass derivation into the HF-041 field contract, so the judge audits the derived fields against the rule the labels follow (next hotfix ID). |
| 2 | The `effective_time` definition asks for the clock time or the defined-term reference ("the Effective Time"). The labels hold the clause saying when the merger takes effect (filing of the Certificate of Merger). | Merger | All 9 merger misarchives have `effective_time` below the bar and sit 0.849 to 0.900, at or just under it. The judge never named the field. | Align the definition with the label convention (or the scorer with the definition), after a near-gold check. Audit `outside_date` too: initial versus extended date. |
| 3 | Correspondence `communication_type` and `intent` follow the content subclass; the specialist answers by carrier. Some sender and recipient labels are first names only, and `action_items` paraphrases score 0. | Correspondence | All 12 correspondence misarchives, every one judged complete: 21 content-versus-carrier fields, 13 partial-name labels, 6 paraphrases. | Give the specialist the content rule for `intent`; repair the first-name labels; credit paraphrased action items in scoring. |
| 4 | The judge parks contracts on fields no label scores (`cuad_clauses` 27, `contract_value` 10, `dispute_forum` 10), and on `party_roles` values the labels confirm (15). The low fields are free-text terms it rarely names: `payment_terms` (named 4 of 26), `termination_notice_period`, `term_length`. | Contract | 28 of 35 contract parks were needed, but 15 of them for the wrong reason. | Label coverage for `cuad_clauses`. Check whether the free-text term scores are still scorer artifacts after SHF-031. |
| 5 | Insurance documents archive at 0.84 to 0.89 on free-text summary fields (`subject_matter`, `keywords`, `damages_description`, `supporting_documents`). | Insurance | 4 misarchives. | Scorer alignment for the insurance summary fields (the open metric-alignment item). |

- **What a fix is worth, as an upper bound on these documents:**
  - Lever 1 removes up to 14 parks (15% of all parks).
  - Levers 2 and 3 address 21 of the 26 misarchives.
- These are in-sample counts on 78 dev documents. Each lever is confirmed only by a paired run that is pre-registered before it starts.

## Figures

![Root causes](park-diagnosis.roots.svg)

![Judge requests](park-diagnosis.requests.svg)

![Fields below 0.9](park-diagnosis.missed.svg)

Data: `park-diagnosis.figure-data.csv` (one row per class and field).

## Method notes

- **The judge's requests** are the union of the back-quoted field names in its findings and the HF-061 flags. The baseline arm has no flags, so its requests come from the findings text alone.
- **Avoidable parks:**
  - a judge park whose extraction scores 0.9 or more;
  - a classification-only park with the class right and the extraction at the bar or unscored.
- **Label artifacts** are three narrow, named rules (`park_diagnosis.label_artifact`). A misarchive counts as an artifact only when every low field is one.
- **Unscored requests are not counted as false alarms.** No label tells whether those requests were right.
- The arms are single runs: the devall review-load readout (PR #576) measured a 28% run-to-run change in judge verdicts. The causes above recur in all three arms, but the counts are not a rate estimate.

## Reproduce

```bash
for a in at-base at-ff at-ff-fl85c90; do
  R=data/runtime/runs/rb1-r13b-devall-rc18-$a
  sandbox rescore $R --dataset-file $R/dataset.jsonl --overlays none --out <dir>/rb1-r13b-devall-rc18-$a
done
python scripts/park_diagnosis.py <dir>/rb1-r13b-devall-rc18-at-base <dir>/rb1-r13b-devall-rc18-at-ff \
    <dir>/rb1-r13b-devall-rc18-at-ff-fl85c90 --figures reports/park-diagnosis/devall-rc18 --out <file>
```
