# Staged production label overlay

The planned v10 label repairs are staged in the mailroom-issues repository, under
`mailroom_cache/v9.3.0/pre-release/v9.3.1-rc.N/`, as a `production-overlay` pre-release. The
overlay is the merged master of the Hub, interim, near-gold and reviewed label layers, stored as
the per-document delta against the Hub v9.3 labels. Production scoring applies it from that
central cache, so every deployment scores against the same labels.

## Using it in a run

```yaml
dataset:
  name: family-corpus            # Hub v9.3 (ff4ca546) or its header-restored successor (cb1e8c98)
  staged_overlay: 9.3.1-rc.19    # a version pinned in config/staged_overlays.yaml
```

Pull the pinned cut before preparing the dataset. This needs GitHub network access but involves
no spend:

```bash
python scripts/pull_staged_overlay.py --version 9.3.1-rc.19
```

**New production slice preparations select `9.3.1-rc.19`** (2026-12-01). Its history follows.

**`9.3.1-rc.10` was selected first.** The cache PR
[mailroom-issues #253](https://github.com/LLM-Mailroom-Services/mailroom-issues/pull/253)
landed on 2026-11-26 as merge commit `acd2133ae615e77b521422b8fdba3fa097e87762`;
its pinned source `cfc351f6` remains reachable from main. All sixteen manifest-bound files
verify, and the rc.9 comparison changes no protected Hub, reviewed, near-gold or owner cells.
The seven production slice configs, their test and these instructions select rc.10 together.
The manifest pin is unchanged. This selects a verified prerelease cut; it does not publish a
stable release, launch or deploy a run, or promote machine annotations to human gold.

Existing run locks retain their approved cut. Resume must refuse a changed config/lock;
start a deliberately new preparation generation to use rc.10 rather than editing a frozen lock.
The later corporate repair and notebook in sandbox #425 are outside this immutable cut.

**`9.3.1-rc.11` was selected next by the seven production slice configs, their test and these
instructions** (owner, 2026-11-28). It is cut from the label-repaired release at sandbox `0e083b71`
(#453) and carries the corporate subclass fields. Its cache PR, mailroom-issues #254, merged with a
merge commit (`21854c61`), so the pinned commit `2873354a` is reachable from mailroom-issues main,
and a fresh pull verifies against the pin. Every slice (100, 250, 500 and full) draws the same
documents, in the same order, under rc.10 and rc.11; only the truth they are scored against
changes. Existing run locks keep rc.10. A review bot flagged the `subsidiaries` value of
`DOC-91af5bdd6f0ad4bb` as listing `Motor Cargo` twice. It does not: the exhibit lists `Motor Cargo,
a Utah corporation` as its own entry, beside `Motor Cargo Industries, Inc.`, so the ten values are
right. Only that entry's evidence span was wrong (it pointed into the longer name); scoring reads
values, not spans. The span is corrected in the catalog and ships in `rc.12`; the cut is never
edited in place.

**`9.3.1-rc.12` was selected next** (2026-11-28). It is cut from the label-repaired
release at sandbox `84360786` (#474): the rc.12 near-gold rounds (the contract target fields of
slices 100, 250 and 500, and the corporate gate fields of 100 calibration documents) and the
corrected Motor Cargo span. Its cache PR, mailroom-issues #255, merged with a merge commit
(`957864c1`), so the pinned commit `715c98e5` is reachable from mailroom-issues main, and a fresh
pull verifies against the pin. Against rc.11 it removes no cell and adds 888, and one reviewed value changes on
purpose (`DOC-971bbacf86cd7a94` `jurisdiction`, a documented absence before). It releases 74
contract and 1 corporate cell that rc.11 held as `disputed_unresolved`. It holds back two
corporate `authorized_capital` cells instead, on documents with the same text whose labels word
the value differently. Coverage is 44,770 of 50,299 cells (43,882 in rc.11). Every slice (100,
250, 500 and full) draws the same documents, in the same order, under rc.11 and rc.12; only the
truth they are scored against changes. Existing run locks keep their cut.

**`9.3.1-rc.13` was selected by the seven production slice configs** (2026-11-28). It is cut from the label-repaired
release at sandbox `d9f0f83f` (#479, after #478): the full-slice contract round, with the
pre-promotion audit that withdrew 33 admitted labels and corrected 48, and the source audit that
checked all 12,109 near-gold labels against their document text. Its cache PR,
mailroom-issues #256, merged with a merge commit (`ebf46ffc`), so the pinned commit `d6f19967` is reachable from
mailroom-issues main, and a fresh pull verifies against the pin. Against rc.12 it removes no cell
and adds 983. Three reviewed `termination_notice_period` values change on purpose, replacing
rc.12's shorter assist values with the fuller wording of the same clause. The same-text
`authorized_capital` pair now agrees, so both cells carry their value. Coverage is 45,753 of
50,299 cells (44,770 in rc.12). Every slice (100, 250, 500 and full) draws the same documents, in
the same order, under rc.12 and rc.13; only the truth they are scored against changes. The 91
CUAD-empty contracts still qualify, with 3 to 9 field labels each. Existing run locks keep their
cut.

**`9.3.1-rc.14` was selected by the eight production slice configs, their test and these
instructions** (2026-11-29). It is cut from the label-repaired
release at sandbox `1c6c65c6` (#503). The production slices read the header-restored text (Hub
branch `correspondence-headers-v9.3`, `cb1e8c98`), and this cut carries the correspondence
`sender`, `recipient`, `additional_recipients` and `communication_date` labels read from that
header. Its cache PR,
mailroom-issues #257, merged with a merge commit (`24b1a281`), so the pinned commit `4197eafe` is
reachable from mailroom-issues main, and a fresh pull verifies against the pin. Against rc.13 the cut removes no cell. Exactly the 972 reviewed header
cells move: 971 change and 1 `communication_date` is added. The other classes' overlays are
unchanged. Header evidence quotes the restored header lines, so 5,177 offset spans locate in the
restored text and the other 9,049 in the v9.3 text. All 3,301 document hashes stay the v9.3
`content_sha256`. `needs_human.csv` grows from 209 to 845 rows. The 636 new rows are header cells
where the older assist CSV disagrees with the reviewed header value; the stager keeps the
reviewed value, so these rows are informational. Coverage is 45,754 of 50,299 cells. Every
slice (100, 200, 250, 500 and full, and the Modal-host variants) draws the same documents, in the
same order, under rc.13 and rc.14; only the correspondence header truth changes. The overlay is a
delta against Hub v9.3 (`ff4ca546`) and also applies on its text-lineage successor `cb1e8c98`, the
revision the slices read. Existing run locks keep their cut.

**`9.3.1-rc.15` was selected by the eight production slice configs, their test and these
instructions** (2026-11-30). It is cut from the label-repaired release at sandbox `644b7804`
with the stager's defined-term rule (#521): a contract party's defined term (`"SIERRA"` beside
`Sierra Mountain Minerals, Inc.`) is no longer listed as a second party, so a model that names
each party once is not scored as missing one. It also carries the correspondence `intent` round
on dev and calibration (#509). Its cache PR, mailroom-issues #258, merged with a merge commit
(`77e9ac2`), so the pinned commit `1ccef980` is reachable from mailroom-issues main. Against
rc.14, 244 contract `parties` cells lose 352 alias elements (none is emptied), 134 `intent` cells
are added and 1 changes, and 5 reviewed `intent` values the round's admission withdrew fall back
to the Hub value. The other classes' overlays and `header_restoration.csv` are unchanged.
Coverage stays 45,754 of 50,299 cells; all 3,301 document hashes stay the v9.3 `content_sha256`
and all 14,600 offset spans locate. `needs_human.csv` grows from 845 to 985 rows, 140 of them
informational `intent` rows where the older assist CSV disagrees and the builder value is kept.
Every slice (100, 200, 250, 500 and full, and the Modal-host variants) draws the same documents,
in the same order, under rc.14 and rc.15; 14 of slice 100's documents get corrected labels.
Existing run locks keep their cut.

**`9.3.1-rc.16` was selected by the eight production slice configs, their test and these
instructions** (2026-11-30). It is cut from rc.15's inputs (sandbox `644b7804`) with the stager
rules from #524. A contract party's short name (`McDATA` beside `McDATA CORPORATION`, or a quoted
`"ELEPHANT TALK"` beside `Elephant Talk Communication Holding AG`) is no longer a second party;
correspondence header names split at a comma (`"Rodriguez", "Carlos"`) are joined back, and
`additional_recipients` loses the message's `recipient`; four contract `effective_date` values
copied from the `expiration_date`, with no evidence of their own, are unlabeled. Its cache PR,
mailroom-issues #259, merged with a merge commit (`564f9bb`), so the pinned commit `82307717`
is reachable from mailroom-issues main. Against rc.15, only 73 cells change: 45 contract `parties`
(55 elements removed, none emptied), 24 correspondence `additional_recipients` and the 4 dates,
whose Hub value is empty. Coverage is 45,750 of 50,299 cells; all 3,301 document hashes stay the
v9.3 `content_sha256`. `needs_human.csv` grows from 985 to 997 rows (the 4 dates, and 8 header
names that read garbled, kept as is). Every slice (100, 200, 250, 500 and full, and the Modal-host
variants) draws the same documents, in the same order, under rc.15 and rc.16; 1 of slice 100's
documents, 8 of slice 200's and 63 of the full slice's get corrected labels.
Existing run locks keep their cut.

**`9.3.1-rc.17` was selected by the eight production slice configs, their test and these
instructions** (2026-12-01). It is cut from the label-repaired release at sandbox `a9cee5a2`
(builder `690a760f`): the dev near-gold expansion and text audit (#531), the six contract runtime
fields as catalog targets with their dev labels (#532), the CUAD-derived contract field audit on
dev (#533) and merger `agreement_date` (#534). Its labels follow the guide's rule that a date the
agreement is only dated, made or entered into as of is not a contract `effective_date`, and the
stager's merger signing-date policy is now `clear`: a merger `effective_date` that is only the
signing date, held as `disputed_unresolved` in rc.16, is a documented absence. Its cache PR,
mailroom-issues #260, merged with a merge commit (`36de6ef8`), so the pinned commit `bd83f30e`
is reachable from mailroom-issues main. Against rc.16 the overlay changes the value or presence of
1,374 cells (1,616 counting cells whose source or evidence alone changed): 1,305 on 260 dev
documents, 43 held-out and 26 calibration merger `effective_date` cells. On dev, 65 contract
`effective_date` cells become documented absences (the agreement is only dated as of a date), 5
populated ones become absences and 13 leave the overlay unlabeled, and 43 mergers gain an
`agreement_date`. Coverage is 46,721 of 50,451 targeted cells (the merger `agreement_date` column
adds 152 targets); all 3,301 document hashes stay the v9.3 `content_sha256`. `needs_human.csv`
holds 1,185 rows. Every slice (100, 200, 250, 500 and full, and the Modal-host variants) draws the
same documents, in the same order, under rc.16 and rc.17; 12 of slice 100's documents, 22 of slice
200's and 279 of the full slice's get changed labels, all contracts and mergers. Scores are not
comparable across the advance. Existing run locks keep their cut.

**`9.3.1-rc.19` is selected by the eight production slice configs, the paid pipeline examples and
these instructions** (2026-12-01). It is cut from the label-repaired release at sandbox `bf63fc84`
(#591, #593), with rc.18's assist CSV and corpus: the column-reading contract and merger signer rule,
the CUAD term/renewal split, one reviewed dev contract term, two reviewed dev corrections (`parties`,
`termination_notice_period`) and the owner's ruling that someone who signs only an appended
instrument is not a signatory. Its cache PR, mailroom-issues #263, merged with a merge commit (`1c78c82`), so the pinned commit
`d78b29b7` is reachable from mailroom-issues main. Against rc.18
the overlay changes 493 cells on 455 documents, 199 of them in value (35 dev, 42 calibration, 122
held-out); the other 294 are `signatories` evidence or agreement only. Coverage is 46,930 of 50,545
targeted cells and `needs_human.csv` holds 1,300 rows (80 changed cells the older assist CSV
disagrees with). Slices 100, 250, 500 and full draw the same documents in the same order under rc.18
and rc.19; slice 200 swaps one merger (three mergers clear the label floor). 7 of slice 100's
documents, 10 of slice 200's and 161 of the full slice's get changed labels, all contracts and
mergers. Existing run locks keep their cut.

**`9.3.1-rc.18` was selected by the eight production slice configs, the paid pipeline examples and
these instructions** (2026-12-01, until rc.19). It is cut from the label-repaired release at sandbox `ccdad3ef`
(#571), with rc.17's assist CSV and corpus. 11 dev corporate `instrument_kind` labels hold the schema
kind (`specimen stock`, `registration rights`) instead of the instrument's title. The 94 reviewed
correspondence subclass corrections of the intent round (#509, 87 dev and 7 calibration documents)
are in the cut, each overriding a different Hub subclass (`gold_override_signoff.csv` 1,198 to
1,292 rows); a run does not apply the overlay's `subclass` (see **Subclass** below), but the
`communication_type` derived from it is a scored field and changes value on 35 of those documents.
Its cache PR, mailroom-issues #261, merged with a merge commit (`6d3433c`), so the pinned commit
`a9cc53ef` is reachable from mailroom-issues main. Against rc.17 the overlay changes 199 cells on
105 documents (98 dev, 7 calibration, no held-out); coverage is 46,815 of 50,545 targeted cells and
`needs_human.csv` holds 1,220 rows (the 35 moved `communication_type` values, which the older assist
CSV disagrees with). Every slice draws the same documents, in the same order, under rc.17 and rc.18;
3 of slice 100's documents, 3 of slice 200's and 36 of the full slice's get changed labels, all
corporate records and correspondence. Existing run locks keep their cut.

- **Pinned, never "latest".** `config/staged_overlays.yaml` names, for each version, the
  mailroom-issues commit and the sha256 of the cut's `MANIFEST.json`. That manifest pins every
  file's sha256, and every pinned file is checked. A cache whose bytes differ from the pin is
  refused when the labels are applied (`prepare_subset` draws first, then applies them), so
  nothing is scored against it.
  A new cut is a new pin entry; an existing entry is never edited.
- **Per-document text check.** A record applies only to the document whose text has its
  `content_sha256`. A changed document keeps its Hub labels and is counted as `stale_rows`.
- **Revision check.** On a Hub source, a resolved revision other than the overlay's
  `base_tag_commit` is refused. A local file source is bound by the per-document text check.
- **Instead of the other overlays, never on top of them.** `staged_overlay` together with
  `interim_labels` or `near_gold_labels` fails at parse.
- **Subclass.** The overlay's `subclass` labels are not applied. Subclass repairs stay with
  SHF-013 (`data/labels/review/subclass_corrections.jsonl`).
- **Corporate subclass fields.** A cut carries a corporate document's subclass fields (`trustee`,
  `registered_agent`, `certifying_officer`, …) once its builder targets them, which it does since
  2026-11-28. The Hub labels none of these fields, so near-gold labels are their only truth, and
  `9.3.1-rc.10` carries none of them. `9.3.1-rc.11` carries 534; a run that must score subclass
  fields needs it or a later cut.
- **Truth precedence.** In the builder, once a reviewed or near-gold label votes, the Hub and the
  sources computed from it (`hub_v9.3`, `interim_derived`, `generated_derived`) count for nothing.
  The provenance records `rule: reviewed_over_hub` only where the votes disagree. Independent
  evidence still counts: `cuad_span`, `interim_gate` and `generated_rule` (a verbatim rule
  match). It can outvote a reviewed label, so the cell can keep a value the Hub shares, and that
  cell is then queued in `needs_human.csv`. So is a reviewed absence over a populated value.
  Where only the Hub and its derived sources contradict a reviewed label, the cut carries the
  reviewed value.
- **Provenance.**
  - The spec hash records `{version, manifest_sha256}`.
  - The run lock's dataset metadata records `staged_overlay` (version, manifest sha256,
    mailroom-issues commit, rows and fields applied, Hub overrides, stale rows).
  - Each prepared row names the fields it took (`staged_overlay.fields`) and keeps every
    replaced Hub value and its presence code (`staged_overlay.overrides`).
  - `sandbox rescore` re-applies the pinned cut the run locked.
- **Overrides.** Hub values the repairs replace are marked `override: true`. They are expected
  (many Hub rows needed repair) and are applied. They also wait in
  `queues/gold_override_signoff.csv` for a person's initials before the v10 release.

## Held-out and calibration impact of a cut

A cut can change truth outside dev through a fixed rule, with no held-out text read. Each such cut
records here which held-out (`config/splits/runbook-v2/heldout.ids`) and calibration cells it changes,
because a score on those sets is then not comparable across the cut.

- **`9.3.1-rc.19`** (against rc.18): held-out: 122 cell values on 108 documents, all from two fixed
  builder rules (no held-out text was read or labeled by hand): contract and merger `signatories`
  (43 contract, 52 merger; the column-reading signer rule and the appended-instrument cut) and contract
  `term_length` (12) and `renewal_terms` (15; the CUAD term/renewal split). Calibration: 42 cell values
  (33 `signatories`, 5 `term_length`, 4 `renewal_terms`), one of them the reviewed `signatories`
  correction of `DOC-a419adc4a0232ea7` (owner ruling on appended instruments), the rest from the same
  two rules. Contract and merger scores on those fields are not comparable across
  the cut.
- **`9.3.1-rc.18`** (against rc.17): held-out: nothing. Calibration: 7 correspondence documents take
  their reviewed subclass and its derived `communication_type` from the intent round, which read
  calibration text by design (#509). Nothing else outside dev.
- **`9.3.1-rc.17`** (against rc.16; overlay cells compared by value and presence, label metadata only):
  - held-out: 43 merger `effective_date` cells on 43 documents (all_cash 18, other 11, all_stock 10,
    mixed_cash_stock 3, mixed_cash_stock_election 1) become documented absences;
  - calibration: 26 merger `effective_date` cells on 26 documents (all_cash 14, other 12), the same way;
  - nothing else outside dev: no contract, corporate, correspondence or insurance cell, and no merger
    `agreement_date` label (that column is targeted on every merger but labeled on dev only).

  Each of those cells was a signing date held as `disputed_unresolved` in rc.16 (unscored). rc.17's
  stager applies the owner's `clear` signing-date policy, so it is a documented absence, and the Hub value
  is empty (no override). A model that predicts a date there now scores a false positive, so merger scores
  on the held-out and calibration sets are not comparable across rc.16 and rc.17. Separately, SHF-026
  (on main, whatever the cut) stops scoring six held-out `bylaws` cells (`acting_body`,
  `action_approved` and `resolutions` on two documents; [scoring hotfixes](scoring-hotfixes.md)).

## Keeping a copy in another checkout

The cache under `data/cache/mailroom_cache/` is gitignored, so a fresh clone has no cut. Either
pull it there (GitHub access to mailroom-issues), or carry a bundle from a checkout that has it:

```bash
python scripts/pull_staged_overlay.py --list                           # pinned versions, cached or not
python scripts/pull_staged_overlay.py --latest --export rc-latest.tar.gz   # pull if needed, then bundle
python scripts/pull_staged_overlay.py --import rc-latest.tar.gz            # in the other checkout
```

- **`--latest`** is the most recent version pinned in `config/staged_overlays.yaml` (highest
  `X.Y.P-rc.N`). It never reaches past the pins, and it does not change which cut a run selects:
  a run still names its `dataset.staged_overlay` version. Production slices select `9.3.1-rc.19`,
  the latest pin.
- **`--export FILE`** writes the verified cut's `MANIFEST.json` and exactly the files it pins as a
  deterministic `.tar.gz`, laid out relative to the cache root (about 7 MB per cut). It refuses a
  cache that does not match the pin.
- **`--import FILE`** accepts only regular files under one pinned cut's path, and nothing the
  manifest does not pin. It unpacks beside the final place and renames only after every file
  matches the pin, so trust still comes from `config/staged_overlays.yaml`, not from the bundle.
  An already cached, verified cut is left alone.
- `--root DIR` or `$SANDBOX_LABEL_CACHE` picks another cache root for every mode.

## Deployments and remote job workers

Run `scripts/pull_staged_overlay.py` at image build time, with `$SANDBOX_LABEL_CACHE` pointing
at the bundled cache, so scoring never reaches the network. Accept a remote result only when
its lock's `staged_overlay.manifest_sha256` equals the pin. This is the same provenance rule as
for dependency snapshots (`docs/dependency-snapshots.md`).

## Exporting the dev set for mailroom-dojo

mailroom-dojo imports rc.19's dev-set labels as a `staged` (silver) layer (alignment plan step
S3, [ADR-0003](adr/0003-gold-and-silver-labels-and-the-gold-gate.md); its `import-staged`, step
G4 there). `scripts/export_staged_dev.py` writes that import's input. It needs the pulled cut, so
the person with access to mailroom-issues runs it, from a clean checkout:

```bash
.venv/bin/python scripts/pull_staged_overlay.py --version 9.3.1-rc.19        # or --import a bundle
.venv/bin/python scripts/export_staged_dev.py --check                         # digest only, writes nothing
.venv/bin/python scripts/export_staged_dev.py --out <dir outside this repo>   # write the export
```

- **Fingerprint.** It reads the cut only after `staged_overlay.snapshot` has matched the cut's
  `MANIFEST.json` to the pin in `config/staged_overlays.yaml` and every listed file to the
  manifest, and it hashes the manifest and the files it reads again as it reads them. A cut that
  differs is refused (exit 2). It never fetches anything. A refusal names paths relative to the
  repository or as `<cache root>/...`, never an absolute path.
- **What it keeps.** The dev set of `config/splits/runbook-v2` only. Its `dev.ids` must be the bytes
  the split's `manifest.json` lists, and the split's `dataset.revision` must be the pin's
  `base_tag_commit`; otherwise the export is refused. Each document's subclass is the cut's, as a
  canonical token, replaced by a reviewed correction from
  `data/labels/review/subclass_corrections.jsonl` where SHF-013 applies one (matched on the Hub
  subclass the correction was reviewed against). That file must be present and be the bytes
  SHF-013 pins; it is read once, and the bytes applied are the bytes hashed into `EXPORT.json`.
  Values and presence come from the cut's `master/*_label_provenance.csv`, the full merged master,
  not the Hub delta in `overlay/`. A documented absence is exported as `schema_documented_absence`.
  Unlabeled, empty and missing cells, and a `disputed_unresolved` cell the needs-human queue does
  not list, are left out and counted. An unknown presence word, or a `content_sha256` that is not
  64 lowercase hex characters, is refused.
- **Bare-bones fields.** Only that subclass's fields in `config/extraction/core_fields_v1.json`
  (class core plus add-on, minus excludes) are kept. A subclass with no entry there gets the class
  core alone; `EXPORT.json` counts those documents per class and subclass
  (`schema_fields.class_core_only`). This file stands in for the dojo's pinned schemas: when the
  dojo pins its own per-subclass schemas (plan step S4), re-run the export against them.
- **Disputed cells are flagged.** Every cell listed in the cut's `queues/needs_human.csv` is
  exported with a `disputed` flag, so mailroom-dojo holds each silver cell that still needs a
  person in one place and can resolve and repair them together. The stager queues a cell it could
  not settle and may leave it `populated`, `documented_absence` or `disputed_unresolved`:
  - a queued `populated` cell or documented absence keeps its value and presence and gains the
    flag: it stays a silver candidate that scoring may use, flagged;
  - a queued `disputed_unresolved` cell has no settled value (the builder writes none, and the
    stager's held interim and same-text values are not truth yet), so it is exported as
    `{"value": null, "presence": "disputed_unresolved", "disputed": <token>}`: the consumer sees
    that the cell exists and is disputed, and can never read it as an absence;
  - a queued `unlabeled`, empty or missing cell stays out, as before, and is counted.

  The flag is a fixed reason token, never the stager's free text (which can quote values or ids).
  A cell queued for several reasons carries the first token in this order:

  | Token | The stager queued the cell because |
  |:---|:---|
  | `disputed_unresolved` | the builder's vote did not settle it (`needs_human` in its provenance) |
  | `assist_value_differs` | the assist CSV holds another value; the builder's was kept |
  | `notice_partly_joined` | assist notice terms were joined only in part; the rest were refused |
  | `magnitude_not_in_text` | a cut-off number phrase could not be grounded in the document text |
  | `owner_decision_pending` | its interim value waits for the owner's audit decision |
  | `signing_date_pending_owner` | a merger effective date that is only the signing date waits for the owner |
  | `partial_date` | the text states only part of a date |
  | `governing_law_unresolved` | a governing-law clause names no jurisdiction the text states |
  | `name_capture` | a name capture is only a corporate suffix or a defined term |
  | `parties_defined_terms` | every `parties` element is a defined-term clause |
  | `garbled_header_name` | a recipient name reads garbled or merged in the source header |
  | `effective_is_expiration` | a contract effective date equals its expiration date without evidence |
  | `same_text_conflict` | documents with the same text hold different values |
  | `other` | a queue reason this script does not know yet |

  Flagged cells are counted in `EXPORT.json` (`needs_human`: `flagged_cells`, per reason token,
  per class and field, cells with several reasons, queued cells left out and queued cells outside
  the export) and in the digest, counts only. The queue file must be listed in the cut's manifest
  and match its sha256, and its row count must equal the manifest's `queues.needs_human`. The
  stager writes the file into every cut, so a cut without it is refused, unless its manifest
  records zero queued cells.
- **Value types.** A number the Hub holds (an insurance claimed amount, for example) is exported as
  that number when the cut's text is the Hub's number, so the dojo, which keeps a Hub value's JSON
  type, sees the staged value equal to the Hub's. The type comes from the cell's own Hub vote in the
  provenance: the Hub holds the same field as a number in some rows and as text in others, so the
  CSV text alone cannot decide it. A staged value that differs from a Hub number stays text and is
  counted (`values` in `EXPORT.json`).
- **What it writes.** `staged_dev.jsonl` has one row per document: `document_id`, `doc_class`,
  `subclass`, `content_sha256` and `fields` (`{name: {value, presence}}`, plus `disputed` on a
  flagged cell). This is row schema 2: `EXPORT.json` records `row_schema: 2` (its own schema is
  `mailroom-sandbox/staged-dev-export/v2`). mailroom-dojo's staged importer must accept row
  schema 2, that is the optional `disputed` key and the `disputed_unresolved` presence with a
  null value, before it reads this export; a reader of the earlier `{value, presence}` shape
  refuses it. `MANIFEST.json` is the cut's own manifest, byte for byte. `EXPORT.json` names the
  cut version, pin and source commits, the sandbox commit and whether its tracked files were
  clean, the split (with its manifest's sha256 and dataset revision) and schema files with their
  sha256, the correction file, the needs-human queue with its flagged-cell counts, the row schema,
  the rows file's sha256, and the cell counts per class, subclass and field.
- **Rules.** `--out` must be a new or empty directory outside the repository. The values come from
  documents, so an export is never committed here. The output bytes are deterministic. The labels
  are silver: importing them does not make them gold.

Hand the three files to mailroom-dojo with the cut version and its manifest sha256.

## Cutting a new version

`scripts/stage_label_overlay.py` writes the cut into a mailroom-issues checkout. It:

- verifies that the builder outputs and script are byte-identical to the named builder commit;
- caches the outputs (data) under `builder/` in the cut, so the cut restages without the
  builder's branch. The script's sha256 and commit are recorded in the manifest; the script
  itself stays in this repository, because mailroom-issues holds no code;
- joins the assist CSV. A cell where the assist differs from the builder goes to
  `queues/needs_human.csv`, except a reviewed duplicate keeper and a reviewed subclass correction
  (`subclass`, `subclass_changed` and the `cuad_family` derived from it), which the assist
  predates;
- rewrites cut-off magnitudes ("eighty (180) days" from a builder grammar that keeps one number
  word) with the document's own spelling, and queues any it cannot ground;
- validates the merged staged (non-Hub) labels against the document text (rc.4 on;
  `validation_repair` in the manifest). Hub-backed cells are not date-, name- or clause-checked;
  only their correspondence `keywords` are cleaned:
  - it keeps only whole ISO dates, maps `cuad_family` to the canonical key the scorer compares,
    and reduces a whole governing-law clause to the jurisdiction it names (found in the text,
    otherwise queued);
  - it drops defined-term aliases, clause fragments, bare defined terms ("the Company") and
    suffix-only captures ("Inc.") from `parties`, unlabels and queues a `name` field holding only
    such a capture (rc.5 on), and de-duplicates entity lists;
  - it trims a describing lead-in from party, advisor and counsel names ("the retention of X",
    "Subsidiary of Y, and X" become X), keeping the evidence quote (rc.6 on);
  - it drops party-role words ("the Customer", "Licensee", "Member"), descriptions of a party
    ("an individual", "your", "the party named above") and alias clauses ("d/b/a X") from
    `parties`, unlabels and queues a party, advisor or counsel name holding only one, and trims a
    role label before a name ("the Supplier: X" becomes X) (rc.7 on). Other name fields, such as
    correspondence `sender`, keep the narrower rc.5 check;
  - it drops from `parties` a defined term that the text gives another listed party: the text
    names that party and, after at most a short description with no other parenthetical, quote,
    "and" or ";", defines the term in a parenthetical (`Sierra Mountain Minerals, Inc., a Colorado
    corporation ("SIERRA")` drops "SIERRA"). The alias of a party that is not listed is kept, as
    that party's only entry (rc.15 on);
  - it drops from `parties` a short name of a longer listed party (rc.16 on): the short name is
    that party without its corporate form ("McDATA" beside "McDATA CORPORATION"), or the party's
    name starts with it and the text quotes it as a defined term ("ELEPHANT TALK" beside
    "Elephant Talk Communication Holding AG"). A name with its own corporate form, or one that is
    more than a corporate form short and not quoted ("John Smith" beside "John Smith Holdings
    LLC"), is kept;
  - it repairs correspondence `sender`, `recipient` and `additional_recipients` read from the
    email header (rc.16 on): a "Last, First" header entry that was split at its comma
    ("Rodriguez", "Carlos") is joined back as "Carlos Rodriguez" when the header holds exactly
    that entry, unless the list already holds the joined name; `additional_recipients` loses a
    name that is the `recipient`; a name that reads merged or garbled in the header ("Daniel C
    Rider dfarmer") is kept as is and queued;
  - it unlabels and queues a contract `effective_date` that equals the `expiration_date` and has
    no evidence of its own, a value copied from the end of the term (rc.16 on);
  - it follows the owner's recorded answer on merger signing dates (rc.7 on). A merger
    `effective_date` that is only the signing date (the date the agreement is "dated as of" or
    "made", with no effective-date wording) is held back as `disputed_unresolved` and queued
    while any `signing_date_as_effective_date` row in `interim_audit.jsonl` still says
    `owner_decides`. When those rows say `clear`, the stager records it as a documented absence;
    when they say `keep`, the date stays. The manifest records the policy it applied as
    `signing_date_policy`. This covers the 23 audited interim dates and the 90 generated ones;
  - it holds back, as `disputed_unresolved` and queued, an interim value whose audit row still
    waits for the owner (`action: owner_decides` in `data/labels/review/interim_audit.jsonl`) and
    the conflicting values of documents that share the same text (rc.5 on);
  - it strips maildir user, folder and timestamp tokens from Hub correspondence `keywords`,
    which makes them Hub overrides for sign-off;
- applies reviewed corrections from `data/labels/review/validation_corrections.jsonl`. Every
  correction needs a note. A populated correction also needs a quote, and the stager refuses
  one whose quote is not in the text. An unlabeled or documented-absence correction may omit the
  quote. A correction that matches no cell is refused;
- writes `queues/header_restoration.csv`: the correspondence documents whose labels (basis
  `original_header`) quote the Enron email header that the cleaned corpus text dropped. Those
  labels stay as truth. The next official release restores the listed header lines into
  `doc_text`, so a model sees what it is scored on. Until then, a miss on those fields can
  reflect the missing header rather than the model.

One kind of catalog label is left out of a cut on purpose:

- a label for a field outside the document's reviewed subclass schema. Today that is six
  `board_resolution` labels (`acting_body`, `action_approved`, `resolutions`) on
  DOC-443542beadaf2839 and DOC-78f2456f571403a9, which a reviewed subclass correction moved to
  `bylaws`. These are low-occurrence fields; see the
  [labeling guide](gold-labels/LABELING_GUIDE.md).

Merger `agreement_date` is not left out: it is a sandbox schema extension
(`mailroom_sandbox.schema_extensions`), so the release targets it on every merger and a cut
carries its labels as merger cells, date-checked like any other date. SHF-025 scores it
([spec](gold-labels/MERGER_AGREEMENT_DATE_SPEC.md)). A cut made before 2026-12-01 has no such
cell.

Commit the cut in mailroom-issues, then add its pin here.
