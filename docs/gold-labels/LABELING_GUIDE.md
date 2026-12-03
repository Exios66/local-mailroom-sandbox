# Near-gold labeling guide

> **Read first (2026-12-03).** What counts as gold has changed: a label is gold only after a signed gold gate round, and everything else, near-gold included, is silver ([ADR-0003](../adr/0003-gold-and-silver-labels-and-the-gold-gate.md)). This page was checked against that record and the current scripts on 2026-12-03; where they differ, the record wins.

This guide is for the agents that write near-gold labels for `scripts/gold_labels.py`. It is the
labeler's whole brief. Anything this guide does not cover goes in `supplementary`, never in a
label.

The labels written under this guide are **silver**, however many passes and reviews agree. A label
is gold only after it passes a signed gold gate round
([ADR-0003](../adr/0003-gold-and-silver-labels-and-the-gold-gate.md)). The names `gold_labels.py`,
`data/labels/gold/` and this folder's name are historical: they hold near-gold (silver) records.

The [near-gold label playbook](NEAR_GOLD_PLAYBOOK.md) covers the round around this guide:
picking targets, dispatching passes, review, admission and advancing labels into production.

Current repair baseline: rc.13's source and contract audits, rc.14's restored headers, rc.15's
intent/defined-party repairs and rc.16's party, recipient and date repairs (checked 2026-11-30 at
`main` source `d6c4885e`), then the 2026-12-01 rounds carried into rc.17 to rc.19: the
correspondence content type, the `instrument_kind` vocabulary, the contract party and signer
conventions, the CUAD term/renewal split and the appended-instrument signer ruling. The newest
staged cut is `9.3.1-rc.19` (`config/staged_overlays.yaml`). Existing labels and immutable cuts
keep their recorded provenance; this guide does not retroactively repair them. Read the
[campaign lessons and admission checks](NEAR_GOLD_PLAYBOOK.md#repair-lessons-and-admission-checks)
before writing a new brief.

## Ground rules

1. **The document's extraction schema comes first.** Each field means exactly what the
   applicable extraction schema and specialist prompt say it means. Corporate records use
   their registered subclass core and entity fields, not the flat core model alone. A label
   must validate against that schema and have a defined scoring role.
2. **Only label from the assigned text.** Never use the filename, external filing metadata, general
   knowledge or another document as evidence. An applicable field not stated after the required
   read/search gets an empty value plus an `absent` reason. An unread, ambiguous, redacted or
   unrepresentable value is held in `supplementary`, not certified as absent. Inapplicable fields
   are omitted from the assignment, not collected as absences.
3. **Quote your evidence verbatim.** Every non-empty value carries one or more `evidence`
   quotes copied character for character from the document (whitespace may differ). Keep each
   quote short: the smallest span that shows the value, such as one header line or one sentence.
   The gate rejects a quote it cannot find in the document, and a quote longer than 400
   characters, or 1,500 for a list field such as a long cc block ("evidence quote too long"): a whole-document quote would support anything.
4. **Closed labels use the listed tokens only.** Never invent a new token or map one to `other`
   unless `other` is the honest answer.
5. **When unsure, say so.** If two readings are defensible, label the better one and describe
   the other in `supplementary.alternatives` for review. Hold the field instead when neither
   reading is adequately supported. Never pad a field to look complete.

The mechanical gate checks types, tokens and evidence occurrence. A date, amount, role word or
name can pass those checks while belonging to a different field, party or record. The independent
read and source review must check that relationship. Two passes agreeing is not proof that the
relationship is right; rc.13's pre-promotion audit withdrew 33 labels and corrected 48.

## Submission format

Write one JSON object per document, one per line (JSONL):

```json
{"doc_id": "DOC-…",
 "labeler": {"model": "<your model>", "role": "label", "batch": "correspondence-020"},
 "fields": {
   "sender": {"value": "Jane Roe", "evidence": ["X-From: Roe, Jane <jane.roe@example.com>"]},
   "communication_date": {"value": "2001-05-14", "evidence": ["Sent: Monday, May 14, 2001 9:02 AM"]},
   "demand_amount": {"value": null, "absent": "no amount is demanded"},
   "urgency": {"value": "routine", "basis": "informational message, no deadline or pressure"}
 },
 "supplementary": {"alternatives": {}, "notes": "", "confidence": {"sender": 0.95}}}
```

- Include every field listed for the document in the batch file, and no other field. The one
  exception is a field you could not decide after reading the whole document: leave it out and
  say why in `supplementary.notes`.
- `value`: the label. Dates are `YYYY-MM-DD`. Money is a number unless the field is a currency
  phrase (contract `contract_value`, corporate `principal_amount` and `exercise_price`).
  Currency phrases use the plain dollar representation described below when supported by
  the source; never convert another currency. Lists are JSON arrays of strings.
- `evidence`: a list of verbatim quotes, each at most 400 characters (1,500 for list fields). Required for every
  non-empty value, except a closed label at its default (correspondence `urgency: routine`),
  which needs a `basis` sentence instead. A closed label that is **not** its default (`urgency`
  other than `routine`) needs at least one quote of three or more words that states the
  pressure, not a single keyword.
- `absent`: required when the value is `null` or `[]`. Say in a few words why ("no addressee:
  press release", "no send date stated").
- `supplementary` (optional, free-form): alternatives, notes, per-field confidence, anything
  else useful later. It is stored apart and never used as ground truth.

## What the gate checks in a value

- **Dates** must be `YYYY-MM-DD` and appear in the quote as a whole date: numeric forms stand
  alone (no digit beside them, so `1/5/2001` is not inside `11/5/2001`; a two-digit year such as
  `5/14/01` counts only for the years 1950 to 2049), and a spelled date must be one date
  expression that holds the month name, the day and the year together ("May 14, 2020",
  "May 14th 2020", "14 May 2020", "14th day of May, 2020"). Only a space, a comma or "day of" /
  "of" may sit between the parts. A time of day or another date in the quote does not support the
  label: "May 14, 2019 ... December 31, 2020" does not support 2020-05-14.
- **Money** is matched on the exact figure, and the quote must show that figure as money:
  a currency marker beside it (`$`, `US$`, `USD`, `dollars`, `€`, `£`) or one of the words
  amount, pay, payment, sum, fee, price, owe, balance or total in the same quote. `$218,440.00`,
  `USD 218,440` and `$2.5 million` support 218440 or 2500000, never a part of the digits;
  "Dated May 14, 2020" supports neither 2020 nor 14. `0` needs a written 0.
  Never use `1_000`, `1e3`, `NaN` or `Infinity`. A currency-phrase field (`contract_value` and merger currency fields) is a
  plain dollar figure the Dojo money scorer parses: `$` and the digits, with commas and cents as
  written ("$250,000", "$400,000.00"). Repeat the phrase as written when it already has that form.
  Otherwise write the same amount in that form: write a scale word out ("$5 million" becomes
  "$5,000,000"), drop a currency code ("US$400,000.00" and "$55,000USD" become "$400,000.00" and
  "$55,000"), and drop a rate ("$40 per month" becomes "$40"). Never compute a total. The quote
  stays the passage as written. For merger fields, the same figure must have a source dollar
  marker (`$`, `US$` or `USD`); a payment word alone is insufficient. Hold a non-US or
  ambiguously qualified dollar amount, an explicit non-dollar amount, or an amount with unknown
  currency: omit the field and explain why in `supplementary.notes`, rather than mark it absent
  or change its currency symbol. Preserve all source qualifiers in the quote and notes. The
  automated check cannot identify every currency qualifier, especially one away from the figure;
  review the surrounding source for currency and hold the field when it is ambiguous.
  `scripts/gold_labels.py check` rejects a `near_gold` phrase that Dojo cannot parse.
- **`party_roles`**: every `"<party>: <role>"` item needs its role word in the quote too
  ("Supplier", "Licensee", plural or defined-term forms are fine); `other` is the only role
  without a word to quote.

## Independent passes

A label becomes `near_gold` when a second, independent agent pass agrees, or when a reviewing
model accepts or corrects it. Record the actual reviewing model. A `near_gold` record is silver:
neither machine review nor a person's review outside a gold gate round makes it gold. Independent means the check labeler works from the document alone and never sees the label
pass; the same model family may write both. `build` refuses to run when a file is given as both
`--label` and `--check`, when a submission's `labeler.role` is not `label` (label and override
files) or `check` (check files), or when one document appears twice among the label files,
the check files or the override files. It also refuses a check submission whose `fields` are
byte-identical (sorted JSON) to the label submission's for the same document, and a label and a
check that carry the same `labeler.batch` out of files with the same content: a copy is not a
second reading. When a check is such a copy (common on a record with one fact, such as a single
filing-number stamp), withhold it and have a reviewer read the source for each field: `add`
takes a document without a check pass only when an `accept` or `correct` review settles every
field its label pass holds. Two free-text readings agree only when both or neither are negated ("not",
"no", "never", "without"). Review decisions (below) need a reviewer, and each one must
match a catalog record. A relabel (`--override`) field replaces the earlier label only when it
passes the gate; if it fails, the earlier label stays and the reject goes to the supplementary
store.

## Review decisions

A reviewing model settles a disputed (or single-pass) field with one JSON object per line in a review file (wrapped here for reading):

```json
{"doc_id": "DOC-…", "field": "urgency", "verdict": "correct",
 "reviewer": {"model": "claude-opus", "role": "review"},
 "note": "optional reason",
 "entry": {"value": "routine", "basis": "informational message"}}
```

`note` is optional; `entry` is required for `correct` and not used otherwise.
The reviewer needs a non-empty `model` and `role`; a missing verdict, a `correct` without an
`entry`, an unknown verdict or two decisions for one field stop the build.

| Verdict | Effect |
|---|---|
| `accept` | the label stands and becomes `near_gold`. On a field an `--override` relabel replaced, the line must also give `value`, equal to the current label (`{"doc_id": "DOC-…", "field": "sender", "verdict": "accept", "value": "Jane Roe", "reviewer": {…}}`); a stale accept stops the build |
| `reject` | the label is dropped to the supplementary store |
| `correct` | `entry` (`value` and `evidence`, as in a submission) replaces the label; it must pass the gate. `value_source` is `review_correction` by the reviewer |
| `accept_check` | adopt the check pass's own entry for this field, quotes and all (write no `entry`; the build takes it from the check submission and gates it). `value_source` is `check_pass` by the check labeler; the verdict stays `accept_check`. The overlay records the actual `reviewer` and uses `near_gold:reviewed_accept_check` (`near_gold:opus_reviewed_accept_check` for an Opus reviewer). |

A corrected or adopted record keeps the label it replaced under `review.original`. The
catalog check (`gold_labels.py check`) requires every `near_gold` record to rest on an agreeing
check pass that passed the gate, or on such a review.

## Adding documents to a built catalog

`gold_labels.py build` rebuilds the whole catalog and needs every label, check, review and
override file the manifest lists in `sources`. `gold_labels.py add` lands the passes for new
documents without them:

```bash
.venv/bin/python scripts/gold_labels.py add --corpus DIR --revision SHA \
    --label add-label.jsonl --check add-check.jsonl [--review add-review.jsonl]
```

It runs the same gates as `build` on the new files (roles, independence, the gate on the
corpus text, reconcile, review resolution). A fatal failure (an input or independence refusal,
a document outside the corpus, an unresolved review, or extended stores that fail
`verify_catalog`) writes nothing. A single field that fails the gate is not fatal: the
document's valid fields are committed and the failed one is kept in the supplementary store as
a `gate_reject` row. That document then has a catalog record, so a second `add` for it is
refused and `review` cannot fill the field (it settles existing records only); use
`add --missing-fields` for a corrected independent pass, or a full `build` given every source. Only one `build`, `add` or `review` writes the
stores at a time: a second one is refused untouched and can simply be run again. It also
refuses a document that already has a catalog record (settle those with `review`), a file name
already listed in `sources`, a review line for a document the add does not carry, and a
document with a label pass but no check pass, because a second add could never complete it. The
one exception is a document whose every labelled field a review given to the same `add` settles:
a `correct`, or an `accept` that names the labelled value. The reviewer's source reading is then
the second reading (use it when the check pass was a copy of the label, and withhold the copy).
Existing records are not rewritten. The new records are appended to the catalog and the
supplementary store, which are swapped in together, and the manifest gains the file names under
`sources`, the new hashes and counts, `added_at` and an `additions` entry. The added records
carry `--revision` in their own `schema` binding; the manifest `binding` still describes the
original build.

`add` only appends. A later full `build` must be given every earlier file and the added ones,
or it rebuilds a catalog without the added documents.

### Adding fields a later guide supports

A later pass often fills fields the original target list did not carry (for example corporate
`filing_number`). `add --missing-fields` accepts documents the catalog already holds, but only
for `(doc_id, field)` keys it does not hold:

```bash
.venv/bin/python scripts/gold_labels.py add --corpus DIR --revision SHA --missing-fields \
    --label gap-label.jsonl --check gap-check.jsonl
```

Every supplied label, check and review line is checked against the catalog before anything is
written. A key that already has a record refuses the whole add: even when the supplied value
equals the stored one, even when only the check pass carries it, and even when a review rejects
it. Settle an existing record with `review`; never re-add it. The document's class,
`content_sha256`, `doc_sha` and source filename must still match the records already in the
catalog, so fields are never mixed across source texts or classes under one `doc_id`. Schema
revision bindings may differ when that source identity is unchanged. The known corporate or merger subclass must also agree with the current corpus; legacy records without
a subclass binding retain their existing metadata. The add still needs both independent passes for each document.

Existing records and their schema bindings are not rewritten. New rows carry the `--revision`
given to this add, and the manifest's `additions` entry records the opt-in mode and refreshes
`target_fields` to the guide's current list.

## Correspondence fields

Source: the pipeline's correspondence specialist prompt (`llm/frozen_v1/correspondence_specialist.txt`).

| Field | Type | Definition |
|---|---|---|
| `sender` | name | Who sent the top message: use the restored header's display name in first-last order, without its address; use the address only when no name is given. Without that header, use the top message's own author. Press or wire: the issuing company or media-contact line. Null only when no sender is named. |
| `recipient` | name | The named addressee: the first `To:` entry as printed (a person, a distribution list or a group such as "All Enron Houston"), else a salutation that names a person or a defined group ("Dear GISB Members", "Houston Attendees:"). A generic salutation ("Dear Friends", "Gentlemen", "All", "To Our Readers") is not a named addressee: null. Press releases and wire articles with no named addressee: null. When several people are in "To", put the first one here and the rest in `additional_recipients`. |
| `additional_recipients` | list | The top message's remaining To names, then Cc names, in first-last order. Each addressee appears once; exclude the primary `recipient`. None: `[]`. |
| `communication_date` | date | The date the communication was **sent**, not a deadline, meeting date or invoice date. Null if no send date is stated. |
| `demand_amount` | money | Exact dollars the sender demands the recipient pay (218440.00 for "$218,440.00"). 0 is a stated amount. Null when no amount is demanded **of the recipient**: an amount that is only reported (an invoice total in an internal follow-up, money owed by someone else, an amount the sender will sue a third party for) is not a demand. Never compute or convert. |
| `action_items` | list | At most 3 concrete actions the recipient is asked to take, with deadlines if stated. None: `[]`. |
| `urgency` | label | `routine`, `time-sensitive`, `urgent` or `critical`. Never null. Neutral or unspecified is `routine`. `time-sensitive`: a near deadline or a dated request. `urgent`: stated urgency ("ASAP", "immediately", "urgent"). `critical`: legal, financial or safety consequences stated as imminent. |

**Restored header.** From text revision `cb1e8c98` (Hub branch `correspondence-headers-v9.3`) each
document starts with its own restored header, which is the top message's header. Take `sender`,
`recipient`, `additional_recipients` and `communication_date` from it: the `X-From` name, the first
`X-To` name, the remaining `X-To` names then the `X-Cc` names, and the `Date` line, with names in
first-last order and no address ("Lavorato, John </O=ENRON/...>" is "John Lavorato"; an address only
when no name is given). The rules below apply to text without that header.

Treat a header's `Last, First` display name as one person, not two comma-separated recipients.
Keep complete groups and distribution-list names. Deduplicate only supported instances of the
same addressee; do not infer that different people are aliases. If the source runs names together
or is garbled, hold the ambiguous identity for review and quote it unchanged in notes; do not
invent a clean name. For a missing-field-only round, do not rewrite an already labelled list:
send its correction through the review workflow.

Legacy v9.3 text (`ff4ca546`) lacks each document's own header. Emails there often carry forwarded
or quoted messages, so the message the document *is* may have no header. Take `sender`, `recipient`,
`additional_recipients` and `communication_date` from the **top message**:

- **A reply typed above quoted mail** (a substantive note with no header of its own, above the
  first header): its author (the signature) is the sender and its salutation is the recipient.
  `additional_recipients` is `[]` and `communication_date` is null unless the reply itself
  states them. The quoted message's people and date go in `supplementary.alternatives`.
- **An unsigned top note directly above a "Forwarded by X on `<date>`" stamp**: X is the sender
  and the stamp's date is the send date.
- **A bare forward** (no note, or only "FYI" / "see below"): fall through to the first message
  that has its own header (a `From:` / `To:` / `Sent:` or `Date:` block, or a sender name and
  date line followed by `To:`, as Lotus Notes prints it). A "Forwarded by … on `<date>`" line
  alone is not that header; record the forwarder in `supplementary.alternatives`.

A signature alone ("Thanks, Jim") is not a header, but
when the document has no header at all, the signature's name is the sender. `action_items` and
`urgency` still describe what the document as a whole asks of its reader. A bare pointer ("please see
the attached notice", "check it out") is not an action item; a direct question or request put to
the reader is. Promotional or bulk mail (newsletters, fare alerts, store offers, event
ticket announcements) has no action items: its calls to action are not requests put to the
reader. Its `urgency` is `routine`: an offer deadline ("sale ends June 10"), a countdown or a
shouted "URGENT" in a mass mailing is sales pressure, not pressure on the reader. Association,
exchange, club and event mailings to a membership or list are bulk mail too: their opt-in asks
(RSVP, enroll, register, file a claim within 10 days, click to acknowledge) are not action items.
A cancellation ("please disregard"), a permission to stop, a suggestion floated to a group or a
rallying statement is not an action item either. A request in a quoted message that the reader made of someone else is not an action
item of this document, unless the top note hands it to the reader ("Please handle"): then the
quoted concrete asks are the action items (the bare "Please handle" is not one) and their
deadline sets `urgency`. An "ASAP" about the sender's own speed, or an already-answered one in
older quoted mail, is not urgency for the reader. A calendar entry's sender is its chairperson or organiser, and its "Date:" is the
event date, not a send date. A meeting reminder or a standing invitation is `routine`; it is
`time-sensitive` when it asks the reader to do or confirm something today, tomorrow or by a
stated near date. Record any other
message's sender or date in `supplementary.alternatives`.

### Correspondence communication type (and subclass)

`communication_type` and the correspondence subclass are the same label: one of `email`,
`letter`, `memo`, `notice`, `demand`, `attorney_demand`, `press_release`, `meeting_request`. The
owner adopted the correspondence specialist's taxonomy (from `correspondence_specialist_condensed_v3`)
as the sandbox truth: **type the content, not the carrier.**

- A memo, letter, notice, demand, press release or meeting request that is sent, forwarded or
  pasted in an email takes that type (a MEMORANDUM / TO-FROM-RE header, a letterhead with
  salutation and signature, a FOR IMMEDIATE RELEASE line). `email` only for ordinary email
  correspondence with no other form inside it.
- A form that is only mentioned or attached ("attached is the press release", "see the demand
  letter") does not make the message that form, and a keyword alone (a headline reporting a
  demand, "meeting" in passing) never decides.
- Published news (wire articles, news items, news digests, newsletters) is `press_release`.
- A demand signed by or sent for an attorney or law firm is `attorney_demand`.

This replaces, for sandbox truth, the corpus's marker precedence (the Dojo's
`CORRESPONDENCE_SUBCLASS_PRECEDENCE`: the first form whose marker appears anywhere in the text).
A Hub subclass that differs is repaired through a reviewed SHF-013 correction in
`data/labels/review/subclass_corrections.jsonl`; SHF-013 moves the derived `communication_type`
truth with it. The first round is
[v93-20261201-correspondence-content-type](../../data/labels/repair-artifacts/v93-20261201-correspondence-content-type/README.md).

### Correspondence intent repair rounds

`intent` uses the pinned Dojo's `schemas/intents.py` and `schemas/scored_enums.py`; it is not a
`gold_labels.py` target in the current `TARGET_FIELDS`. Do not add it to an ordinary catalog
submission. An explicitly scoped intent repair uses the reviewed interim workflow from the
[intent round](../../data/labels/repair-artifacts/v93-20261129-correspondence-intent/README.md),
with a fresh dev/calibration queue, independent reads and source review.

Read the restored subject and top message's own words. A bare FYI forward takes the forwarded
purpose; a substantive top note takes its own purpose. Use only `payment_demand`, `notice`,
`analysis`, `request`, `update`, `meeting_invite`, `press_communication`, `other`:

- A payment or cure demand is `payment_demand`; a meeting/call proposal is `meeting_invite`.
- An announcement to a group is `notice`; one person's work-status report is `update`.
- Published news, press releases and newsletters are `press_communication`.
- A request needs an actual main-purpose ask; a courtesy closing does not make it `request`.
- `other` is a residual purpose, not a substitute for uncertainty. Record alternatives for review.

That round reviewed disagreements, agreements proposing a change to Hub, and contradictions of
earlier reviews. Its admission rule required at least two of three source readers to agree and
a high-confidence review, or all three to agree; a review-only third label, unresolved low
confidence and manually labelled Hub controls were held. Reuse that rule only in a campaign
that declares it before admission. Header-derived intent must be evaluated on restored text:
SHF-019's header-field guard does not make body-only intent evaluation equivalent.

## Corporate record fields

Source: the pipeline's corporate records specialist prompt and the Dojo corporate schema.

The authoritative subclass definitions are `SUBCLASS_SCHEMAS` and
`corporate_record_json_schema` in the pinned Dojo's `schemas/corporate_record_schema.py`.
The batch includes each assigned entity field's exact description, type and where to look.
Use only its assigned, still-missing fields. Existing near-gold values are protected.
Never replace a subclass fact with a generic summary, a guessed entity or an empty filler.
If evidence is ambiguous or the representation cannot express it, omit the field and retain
the passage and issue in `supplementary`.

| Subclass | Dedicated entity fields | Evidence scope |
| --- | --- | --- |
| `bylaws` | `certifying_officer`, `last_amended_date` | The certifying officer and latest stated amendment/restatement date. |
| `articles_of_incorporation` | `incorporators`, `registered_agent`, `authorized_capital` | Formation signers, service agent and capital article, exactly as written. |
| `certificate_of_formation` | `organizers`, `registered_agent` | Formation signers and service agent; omit `authorized_capital` entirely. |
| `charter_amendment` | `amended_provisions`, `approval_date`, `prior_entity_name` | Each amended provision and actual approval/name-change recitals. |
| `powers_of_attorney` | `principal`, `attorneys_in_fact`, `authority_scope`, `expiration_date` | Grantor, appointed persons, grant clause and stated expiration. |
| `subsidiary_list` | `subsidiaries`, `subsidiary_jurisdictions` | Every listed legal name and distinct jurisdictions as printed; do not substitute one subsidiary's jurisdiction for the parent. |
| `rights_instrument` | `instrument_kind`, `holder`, `rights_agent`, `securities_covered`, `exercise_price` | Instrument title, actual named parties, operative grant and stated price. |
| `indenture` | `trustee`, `guarantors`, `securities_series`, `principal_amount`, `maturity_date` | Actual trustee/guarantors and operative securities terms; distinguish specimen forms. |
| `board_resolution` | `acting_body`, `action_approved`, `resolutions` | Acting body and each actual resolution, preserving conditions and negation. |
| `officer_certificate` | `certifying_officer`, `officer_title`, `certified_matter`, `addressee` | Signing officer, title, certified facts and actual relying party. |
| `other` | Applicable core only | No invented extension fields. |

**Low-occurrence fields: `board_resolution`.** `acting_body`, `action_approved` and `resolutions`
are scored on very few documents: the subclass registry marks all three `thin` (three labeled
documents, one in dev and two in heldout), so a score on them is an anecdote, not a rate. Two
further documents, DOC-443542beadaf2839 and DOC-78f2456f571403a9, were labeled as board resolutions
and then moved to `bylaws` by a reviewed subclass correction (each is titled "Amendment to
Bylaws"). Their six catalog labels for these fields are kept as a record of that reading, but the
fields are outside a `bylaws` document's schema, so no staged cut carries them and nothing scores
them. That is intended. Do not relabel the two documents as board resolutions to recover the
cells, and do not count the six as missing coverage.

The shared core fields below apply only where the registered subclass permits them.
In particular, `subsidiary_list` excludes core `signatories`, `jurisdiction` and
`filing_number`; `indenture` excludes `filing_number`. Do not spend label/check work
documenting absence on these inapplicable fields. Current curated production guidance defines
permitted core `jurisdiction` as the entity's organisation state/country, including for an
indenture; do not substitute the governing-law clause. Older source reviews and registry text
may use a different convention. Flag that conflict for a scoped review rather than rewriting
existing truth from this guide alone.

Every populated scalar and every list member needs a short verbatim source quote. Lists
must cover the relevant document content, rather than an arbitrary first row. Keep source
spelling and qualifications; do not calculate new dates, totals or inferred relationships.
An overlapping short name is not proof of a duplicate: a subsidiary list may separately name
both `Motor Cargo` and `Motor Cargo Industries, Inc.`. Quote each complete entry so its stored
offset cannot bind to a substring in the other entry. `subsidiary_jurisdictions` is the set of
distinct stated jurisdictions (SHF-022), not one repeated jurisdiction per subsidiary.
The currency-phrase rule above permits formatting the same stated amount as a plain dollar
figure (including expanding a scale word), while preserving the original quote.
An absent applicable field requires a documented source read, and is reported separately
from populated field-level scoring coverage.

For `prior_entity_name`, the document must actually change this entity's name; a former name
merely recited in its heading or history is not that fact. `approval_date` needs the stated
board/stockholder adoption or approval, not merely a signing or filing date. A specimen's blank
holder, amount or execution block is not a named holder, monetary value or actual signature.
Preserve capital units and qualifications; do not compute a total or infer a relationship from
shared names. If identical source text produces different values for the same applicable field,
source-review the discrepancy before admission; never copy one document's answer as evidence
for another merely because its ID, filename or text resembles it.

| Field | Type | Definition |
|---|---|---|
| `entity_name` | name | The corporation or entity the record is about, full legal name as written. |
| `effective_date` | date | The date the record takes effect, or its adoption or filing date when no effective date is stated. |
| `filing_number` | id | The official filing or document reference number printed on the record (for example an SEC File No. or a state charter/document number), transcribed exactly as written: keep leading zeros and punctuation (`0-1234`, `0012345`). `0` is a stated number. Never use an SEC exhibit number, a form label ("Form 10-K"), a mailing address or the document's year. Null only after the full read (and the long-document search below) finds no official number; when the candidate number is ambiguous, leave the field out and record it in `supplementary` instead of guessing. |
| `signatories` | list of names | People who sign the record (officers, directors, incorporators, grantors), as printed in the execution block. `[]` when there is no execution block. |
| `jurisdiction` | name | The state or country under whose law the entity is organised (for example "Delaware"). |
| `record_type` | enum | Set by the kind of record, not by a general reading of the value's name: a certificate or articles of incorporation or formation, or a charter amendment or restated charter, is `articles_of_incorporation`; bylaws are `bylaws`; a rights instrument (stockholder rights, warrants, preferred-stock or specimen stock certificate) is `rights_instrument`; a power of attorney is `powers_of_attorney`; an officer's certificate, board resolution, indenture, subsidiary list or any other record is `other`. Never an SEC form type. |
| `intent` | enum | Set by the kind of record: a charter or charter amendment is `entity_formation` (even though an amendment does not form the entity); bylaws and an officer's certificate are `governance_rules`; a board or stockholder resolution is `corporate_action_approval`; an indenture or rights instrument is `investor_rights`; a power of attorney is `authority_delegation`; a subsidiary list or any other record is `other`. |

`entity_name` is the entity the record itself names, not the filer of the EDGAR submission it
came from; null when the record never names it (for example a list of subsidiaries or a power of
attorney that names only the attorney-in-fact). A signatory has signed: an `/s/` or a filled
signature in an execution block. Names typed under blank signature lines, marked `*` as
previously filed, or named only in an opening certification or a notary acknowledgment are not
signatories, so a record nobody signed is `[]`. When no effective, adoption or filing date is
stated, the record's own signing or as-of date is its `effective_date`. A filing that bundles
several records (articles plus later amendments, several powers of attorney) is labelled by its
first record for `effective_date` and `jurisdiction`; `signatories` lists everyone who signs any
of the bundled records, but not a Secretary of State's certifying signature.

## Contract fields

Source: the Dojo contract schema (`cuad_schema.CONTRACT_EXTRACTION_FIELDS`), which defines the
pipeline's `ContractExtraction` v2 fields.

| Field | Type | Definition |
|---|---|---|
| `agreement_date` | date | The "dated as of" or signature date. |
| `expiration_date` | date | End of the initial term when the text states it as a date; else null. |
| `signatories` | list of names | Persons who actually sign the contract for a party, supported by an executed signature block, each once. Every column of a side-by-side block counts. A witness, attester or notary is not a signatory, and typed names beneath blank signature lines are not signatures. Someone who signs only an instrument appended to the agreement (a guaranty, consent or acknowledgment after its signature blocks) has not signed the agreement and is not a signatory. |
| `party_roles` | list | One `"<party>: <role>"` line per party. Role is one of `licensor`, `licensee`, `supplier`, `customer`, `distributor`, `reseller`, `franchisor`, `franchisee`, `service_provider`, `client`, `sponsor`, `agent`, `principal`, `partner`, `lender`, `borrower`, `other`. |
| `termination_notice_period` | free text | Notice needed to terminate the contract or to stop a renewal, as stated. |
| `contract_value` | money (text) | Monetary consideration as a plain dollar figure Dojo parses ("$2,000,000"): a scale word written out, no currency code, no rate ("per month"). $0 is a stated amount. Never computed. |
| `dispute_forum` | name | Courts or arbitral seat for disputes, kept separate from governing law. |
| `payment_terms` | free text | How and when the consideration is paid, as stated. |
| `territory` | free text | The stated territory of the grant, distribution or service. |
| `document_name` | name | The agreement's own title as printed ("Distribution Agreement"), not an exhibit or filing caption or a cited earlier agreement. |
| `parties` | list of names | Each distinct contracting party once, by its full legal name as written; a defined short name is not another party. Follow the agreement's own definition of the Parties: an entity that signs only for a stated limited purpose ("for purposes of Section 21.10 hereof only", a guarantor or joinder signer) and is outside that definition is not a party. |
| `effective_date` | date | A defined Effective Date or a stated effective or commencement date. Null when the agreement is only dated, made or entered into as of a date (that is the agreement date) or when only an event sets it. Never an expiration date. |
| `term_length` | free text | Duration of the agreement's initial term as stated ("five (5) years from the Effective Date"), not a renewal, notice or other sub-period. |
| `renewal_terms` | free text | Renewal, extension or evergreen rollover of the agreement as stated, with its period and mechanism. |
| `governing_law` | name | The jurisdiction whose laws govern, from the governing-law sentence, not the forum, venue or a one-provision carve-out. |

### Contract repair checks

The first nine fields in the table are the original catalog targets. Since the
[contract runtime-field round](../../data/labels/repair-artifacts/v93-20261130-contract-runtime-fields/README.md)
the other six runtime `ContractExtraction` fields are tier-2 targets too; before it the release
filled them only from CUAD spans (`generated_derived`). The table text is the prompt guide (the
subclass registry and `schema_guide` carry it to the specialist). Labels follow these stricter rules:

- `document_name` (name): the agreement's own title as the document prints it ("Distribution
  Agreement"), not an exhibit number, a filing caption or a cited earlier agreement.
- `parties` (list of names): each distinct contracting entity once, by its full legal name as
  written in the preamble or signature blocks. A defined short name is not another party. Every
  item needs its own supporting quote.
- `effective_date` (date): the date the text says this agreement takes effect or commences
  ("effective as of", a defined "Effective Date", "shall commence on"). A date the agreement is
  only dated, made or entered into as of is the `agreement_date`, not evidence of an effective
  date; record that case with an `absent` reason beginning `signing_date_only:` and the date in
  `supplementary`. Never copy `expiration_date`. A date fixed only by a future event (a closing,
  a filing, the later signature) with no calendar date is absent.
  The prompt guide and this rule agree: the guide asks for null when the agreement is only dated
  as of a date. A value predicted on a documented absence scores as a false positive and a
  hallucination (SHF-001), so a `signing_date_only` row penalizes a copied signing date.
- `term_length` (free text): the duration of the initial term as stated ("five (5) years from
  the Effective Date"), not a renewal period, a notice period or a sub-period (a warranty, a
  non-compete). An initial term stated only as an end date keeps that wording.
- `renewal_terms` (free text): the stated renewal, extension or evergreen rollover, with its
  period and how it happens ("automatically renews for successive one (1) year terms unless
  either party gives notice"). A mutual option to "negotiate an extension" with no renewal
  mechanism is stated as written; no renewal language is an absence.
- `governing_law` (name): the jurisdiction whose laws govern, as named ("State of New York"),
  not the forum or venue. A carve-out for one provision (an arbitration act, an IP statute) is
  not the governing law.

- **Parties and roles:** one contracting entity per party. Keep its supported full legal name;
  a defined term or a short name of that same party is not another party (rc.15/rc.16). Do not
  merge separately named entities merely because one name contains the other. The role word
  must describe that party in this agreement; its occurrence elsewhere in the quote is
  insufficient. Use `other` only after checking that the source assigns no registered role.
- **Dates:** distinguish the current agreement's dated-as-of/signature date, its effective
  date and the end of its initial term. A cited earlier agreement, a press dateline or an
  EDGAR filing date does not establish the agreement date. Never copy `expiration_date` into
  `effective_date`. Rc.16 withdrew four unsupported copied dates as **unlabelled**, not proved
  absences. A relative term is not a calendar expiration date; do not calculate one. A blank,
  redacted or OCR-ambiguous date is held when a date may be present but cannot be read reliably.
- **Money:** `contract_value` must represent the agreement's stated consideration. Do not
  select one instalment, price component, consultant's share purchase, support fee beside other
  purchases or one-way minimum-purchase floor as the agreement value. Hold a schedule or
  conditional value that one scalar cannot faithfully represent. Formatting a stated scale
  word as digits is allowed; calculating or converting a total is not.
- **Notice and duration:** keep units, triggering event, kind of notice, conditions and
  operators such as `at least`, `not less than`, `within` or `no more than`. Cover each stated
  termination/non-renewal kind. Do not substitute a cure period, store-vacate notice or renewal
  option exercise for a termination notice. Explicit immediate termination can be a stated
  condition, not an absence. Keep initial term and renewal period distinct. SHF-024 credits
  a duration stated in the right CUAD span; it does not validate the field's semantic scope.
- **Payment, territory and forum:** preserve the operative agreement's payment consideration,
  grant/service territory and court/arbitral seat. Capital contributions, an expense-only
  sentence, another venture's territory, an exhibit undertaking's forum or an appointing
  office do not establish those fields without source support for this agreement. Hold
  redactions or incompatible alternatives rather than assembling a plausible answer.

## Merger agreement fields

These are the 17 direct fields: the 16 the pinned Dojo `MergerAgreementExtraction` v2 and
runtime model define, and `agreement_date`, which the sandbox applies ahead of both
(`schema_extensions`; [spec](MERGER_AGREEMENT_DATE_SPEC.md)). Use only the assigned missing fields and the corpus's observed subclass; never infer
or change the subclass from consideration answers or a submission. An unknown subclass is
held. Do not label derived `merger_consideration` or `maud_clauses`, or inapplicable
`intent`, `subject_matter` or `keywords`. Each populated list member needs its own
supporting quote. Use `[]` or null only after a documented search for an applicable field.

| Field | Type | Definition |
|---|---|---|
| `document_name` | name | Agreement title as stated. |
| `parties` | list of names | Every contracting entity the preamble names, as written: Parent, each Merger Sub and the Target. |
| `acquirer` | name | Parent acquiring the target, not its merger subsidiary. |
| `target` | name | Target company, not the parent or merger subsidiary. |
| `merger_sub` | list of names | Merger subsidiary or subsidiaries as written. |
| `signatories` | list of names | Persons who actually sign for the parties; do not invent names from blank signature lines. Someone who signs only an appended instrument (a guaranty, support agreement or joinder after the signature pages) is not a signatory. |
| `agreement_date` | date | The date the merger agreement itself is dated, made, entered into or executed ("dated as of"), YYYY-MM-DD. For an amended and restated agreement, the restated agreement's own date. Never the Effective Date, Outside Date or a filing date. Null when no complete calendar date is stated. |
| `effective_date` | date | Actual merger Effective Date only when a calendar date is stated, not the execution or dated-as-of date. |
| `effective_time` | free text | The clause that sets when the Merger becomes effective, as stated (for example on filing of the Certificate of Merger with the Secretary of State, or a later time agreed and specified in it), or a stated clock time and zone; never the bare defined term ("the Effective Time"). Distinct from execution and the Effective Date. |
| `governing_law` | name | Governing-law sentence, distinct from dispute forum and from a financing-source or entity-law carve-out. |
| `per_share_cash_amount` | money (text) | Stated cash per target share, not aggregate equity or debt value. |
| `exchange_ratio` | free text | Stated parent shares per target share. |
| `target_termination_fee` | money (text) | Stated fee payable by target, distinguishing conditions and caps. |
| `parent_termination_fee` | money (text) | Stated reverse termination fee payable by parent, distinguishing conditions and caps. |
| `outside_date` | date | Actual Outside or End Date, distinct from execution and Effective Date. |
| `financial_advisors` | list of names | Every financial advisor named, including in the brokers and fairness opinion provisions. |
| `legal_counsel` | list of names | Every law firm on the notice copy-recipient lines, for each party, not financial advisors. |

For money use the plain dollar figure only for a source-supported dollar amount, as in the currency
rule above; never infer a figure, convert currency, calculate a total or choose among ambiguous
conditional fees. Record conditions and caps in supplementary notes and hold a field if one
scalar cannot faithfully represent it. Dates require a complete source calendar date in ISO
form. Although the registry permits relative `outside_date` strings, hold relative or
conditional dates in this pilot. Do not use the agreement's execution or dated-as-of date as
the actual Effective Date without explicit source support. Never fill placeholder people.

**Sandbox schema extension: `agreement_date`.** For an amended and restated agreement, record
the original agreement's date under `supplementary.alternatives`. The pinned Dojo
`MergerAgreementExtraction` v2 has no such field; the sandbox labels, extracts and scores it
through hotfixes until a vendor refresh ships it ([spec](MERGER_AGREEMENT_DATE_SPEC.md)). It is a
target like the other 16: the queue lists it, the overlay exports it and a staged cut carries it.
When a merger `effective_date` candidate is only the signing date, record `effective_date` as
absent and label the date here.

For `all_cash`, examine per-share cash; for `all_stock`, the exchange ratio; for
`mixed_cash_stock`, both; for `mixed_cash_stock_election`, the election and both forms; for
`other`, examine the stated terms. These are search priorities, never proof that a blank field
is absent. For long agreements, read the first and last 15,000 characters and conduct an
exhaustive per-field anchor search across the rest, including definitions, consideration,
closing, effective time, termination, fees, advisors and notices. Read surrounding passages,
record ranges searched, and hold ambiguous source evidence in supplementary notes.
An outline or table-of-contents entry is a locator, not evidence of the operative provision.
Long nominal headings may be genuine sections; locate and read the clause rather than discarding
it by heading length. MAUD answers or excerpts must belong to this exact agreement and question;
the known duplicate-text and excerpt-ownership findings are in the
[CUAD/MAUD handoff](../../data/labels/repair-artifacts/v93-20261129-cuad-maud-handoff/README.md).
Do not expand a collapsed MAUD key into newly invented field truth.

## Long documents

Short documents (under about 40,000 characters) are read in full. For a longer one, read the
first 15,000 and the last 15,000 characters in full, then search the rest (Grep on the file)
for each missing field's anchors: execution blocks ("IN WITNESS WHEREOF", "By:", "/s/",
"Name:"), official identifiers ("File No.", "File Number", "Document No.", "charter number"),
dates ("dated as of", "effective", "as of the", "day of"), organisation ("organized
under", "incorporated under", "a Delaware", "State of"), and for contracts "terminate", "notice",
"term", "territory", "fee", "payment", "arbitration", "courts of". Read the passages around each
hit. Declare a field absent only when the full read or this search finds nothing, and say in the
`absent` reason which it was ("not found in full read" or "not found by search").
Record the text revision, ranges read and per-field search anchors in `supplementary.source_read`.
A failed/incomplete search operation or uninspected hit cannot establish absence. Check bundled
records and execution pages for scope before treating the first match as the answer; record a
source defect or unresolvable OCR in notes instead of normalising it into a confident value.
