# DRAFT v3: a microscopic "critical fields" review gate, per document class

Status: **planning only. Not built, not committed, not pushed.** Nothing here touches the pipeline,
the scoring, or `main`.
Branch: `plan/class-key-fields` (from `origin/main` `efb11c55`).

## Decisions so far

- **Scoring is not touched.** The Dojo scorers, their tuning, the headline rules (SHF-020/021) and the
  existing run scoring stay exactly as they are. This plan adds no new score and replaces nothing.
- **Two to four critical fields per class.** If one of them is missing from an extraction, the
  document goes to human review instead of the archive. That is the whole rule.
- Everything else is out of scope for now. Fields get added later, one at a time, after tuning.
- The review rule is a presence check (empty or not). It does not judge correctness, so it needs no
  0/1 conversion of graded scores.

## Proposed critical fields

Chosen because each (a) is a field the Dojo registry lists for every subclass of the class and
(b) is almost always stated in a real document. Presence is measured from the gold candidate labels
in `data/labels/gold/` (rows labelled `populated` versus `schema_documented_absence`), and from
the registry's Hub coverage for insurance.

| Class | Critical fields (missing -> human review) | Evidence |
| --- | --- | --- |
| contract | parties | 65/65 labelled documents, every subclass labelled (16 of 25 covered). `document_name` fails: 49/50 |
| merger_agreement | acquirer, target, signatories (parties is a 4th candidate) | acquirer 29/29, target 24/24, signatories 57/57, each 100% in all 5 subclasses. `parties` is 50/50 but labelled in only 4 of 5 subclasses |
| corporate_record | none yet | no field is present on every document. `entity_name` is 92%; the fields at 100% belong to a single subclass; `record_type` is filled by HF-001 so it can never be missing |
| correspondence | communication_date (urgency is a possible 2nd) | communication_date 999/999 in all 8 subclasses; urgency 1000/1000 but it is an inferred label, not a stated fact. `sender` fails: 999/1000; `recipient` fails: 970/1000 |
| insurance_claim | claim_number, policy_number, insured_party, insurer | each 1,100/1,100 in all 6 subclasses (Hub labels). `policy_number` caveat: property notices print `[REDACTED]` in the header; the number is in the attachments |

Rule applied (your decision): a field is critical only if **every labelled document has it**. A single
miss in the labels disqualifies it, because a miss in production could then be a true absence and
would park a good document. Merger `acquirer` and `target` were already 100%; contract
`document_name`, correspondence `sender`/`recipient` and corporate `entity_name` fell out. The 100%
is measured on the labelled sample only, not the whole corpus, so it is evidence and not proof.

## Fields I considered and left out

| Field | Why not critical |
| --- | --- |
| contract agreement_date | 84% overall but only 25% in the weakest subclass |
| contract effective_date | 29% populated; 65 documented absences in rc.17 (signing date only) |
| contract governing_law, term_length, renewal_terms | 76% / 60% / 59%; 0% in some subclasses |
| merger effective_date | 0% populated (43 + 26 documented absences in rc.17) |
| merger agreement_date | looks 100% populated, but it is scored by sandbox hotfixes that I have not reviewed |
| corporate jurisdiction | 93% overall, but not applicable to one subclass |
| corporate signatories | 72%; 39% in the weakest subclass |
| corporate filing_number | 23%; 7 of 11 subclasses do not use it |
| correspondence communication_type | deliberately nullable in the prompt |
| correspondence urgency | 100% present but not essential to routing the document |
| insurance adjuster, denial_reasons | 14% and 3% populated; absent by design |

## Caveats on the evidence

- The gold labels are candidate labels on targeted subsets, not a random sample. Field counts per
  class differ (contract `parties` was labelled on 65 documents; most contract fields on 400+).
  Treat the percentages as a guide, not a guarantee.
- Not every subclass appears for every field in the labels, so "all subclasses" rests on the Dojo
  registry for applicability and on the labels only for how often a value is present.
- Insurance coverage is from the Hub labels. Property notices print the policy number in
  attachments when the header says `[REDACTED]`, so an extractor that misses it will park the
  document. That is a deliberate review, not a false alarm.

## How it would be built (after approval)

- A small reviewed file, for example `config/critical_fields.yaml`: per class, the 2-4 field names,
  and the rule for "missing" (null, empty container or empty string; whether the literal
  `"unknown"` counts is an open question). Hashed into the run lock so a changed list is visible.
- The vendored graph is never edited. Routing would be a new default-off `HF-*` hotfix in
  `src/mailroom_sandbox/vendor_hotfixes.py`, fingerprint-bound and checked by preflight, parking with
  reason `missing_critical_field:<field>`.
- Default **off**: every existing spec routes unchanged. Follows `docs/critical-regressions.md`
  rows 17 and 22 (a routing change must not move documents between review and archive without a
  mark; it must be bounded).
- It runs as its own separate run, beside the existing scoring, so results are never mixed with
  the current headline.
- No paid run is part of this plan; spend stays behind the human initials gate.

## Before any spend: an offline estimate

Replay finished runs' stored answers against these lists (no model call) and report, per class, how
many documents would park for each critical field, and how many of those the Dojo already scores as
wrong. Tune the lists from that, then grow them. Choose fields by importance, not by how well they
score, so the evaluation set is not tuned on.

## Relation to the existing extraction gate

The Decisions-API gate (`config/decisions/extraction_gate_v1.3.0.yaml`) already lists wider key
fields and judges whether values are supported; its routing is advisory only. This plan is a
separate, deterministic, much smaller rule. The two can run side by side. Question sets are
byte-hashed and never edited, so any change to the gate would be a new version.

## Audit against the repo's protocols (checked at `origin/main` `efb11c55`)

Sources read: `docs/vendor-hotfixes.md`, `docs/scoring-hotfixes.md`, `docs/numbering-reservations.md`,
`docs/critical-regressions.md` (rows 1-44), `docs/agent-dispatch.md`, `AGENTS.md`,
`config/runs/production/slice-0100.yaml`, `src/mailroom_sandbox/vendor_hotfixes.py`.
Nothing was run; these are read-only findings.

### Findings that change the plan

1. **Two critical fields can never be missing.** HF-001 fills a null corporate `record_type` from
   the subclass, and `merger_consideration` is derived from the subtype (HF-030 also sets it from
   the sorter). A presence check on them never fires, and critical-regressions row 29 warns about
   copying the sorter's type into an empty field. Removed from the lists above.
2. **The rule duplicates part of HF-030.** The merger `gap_retry` already re-reads empty required
   entity fields from located sections before the extraction finishes. The missing-field rule must
   run **after** that retry, or it parks documents the retry would have filled.
3. **There is a precedent to copy: HF-035 / HF-036.** HF-035 parks an extraction under a per-class
   floor through a `graph.route_spec` rule (extract, retry_extract, judge_verify, arbiter,
   boss_escalation) ahead of any `decision_point:*` rule. HF-036 adds the `below_archive_floor`
   review cause so the gate counts it. This plan needs the same pair: a routing rule plus a review
   cause, `missing_critical_field:<field>`. Without the cause the park is unmarked (row 22).
4. **Config shape.** HF-035 and HF-037 take per-class keys under `confidence.by_class.<class>` and
   refuse a top-level value. Put the critical list there (or beside it), hashed into the lock, so a
   changed list makes resume refuse (row 9) and preflight check it.
5. **Re-read before park, and bounded.** Rows 17 and 37: a retry loop or a confidence-only re-read
   spends full extractions. Allow at most one targeted re-read for a missing critical field within the
   class `retry_max` and the HF-018 governor budget (20 calls, mergers 24), then park.
6. **Skip verification on a certain park.** Row 38 / HF-040: a document that can only park should
   not spend judge, arbiter or boss calls. A document parked for a missing critical field is settled
   once its re-read is spent.

### Pitfalls to design for

- **Present but wrong still archives.** The rule only catches absence. That is intended (scoring is
  unchanged), but say so in every report so the review-rate drop is not read as accuracy.
- **What counts as empty.** Empty list (`parties: []`), whitespace, `"unknown"`, `"N/A"` and
  `[REDACTED]` (property notices print `[REDACTED]` in the header, and the number is in the
  attachments for 71 of 184). Pin one definition, test each case.
- **Redacted is its own label state (owner ruling, pilot25, 2026-12-08).** A value the document
  mentions but blacks out (e.g. payment due "[*] days") is neither a value nor `absent`: the guide's
  hold exists precisely because marking it absent would tell the scorer an empty answer is correct.
  Gold labels need a third outcome — `redacted` — recorded with the surrounding quote, so the cell
  closes instead of staying open for an owner ruling. The same field read from the un-redacted
  original would carry the real value; `redacted` means "unanswerable from this copy". For routing:
  a redacted critical field must not park the document (the model cannot recover what is blacked
  out), and scoring must exclude it from the denominator rather than count it wrong. Pilot25 has 4
  such cells (contract DOC-2082cea97e9eace8 payment_terms; corporate DOC-cf5cfdf8b85b917e
  principal_amount, maturity_date; filing_number is a separate case — not a target field for that
  subclass). Decide: does `redacted` also cover conditional values ("unless the SOW provides
  otherwise") or only blackout marks?
- **Documented absences.** The labeling guide has `absent` reasons. A field that is legitimately
  absent for a document must not park forever; decide whether a documented absence excuses it.
- **Wording trap for the gate.** The extraction gate treats an empty field as correct when the
  document does not state it. Two reviewers disagreeing on the same empty field would be confusing;
  the new cause must be distinct from gate verdicts.
- **Registry applicability (row 27).** A critical field must be in the schema HF-023 actually sends
  for the document's subclass. Verify with `sandbox schemas build --check`. An unknown, `other` or
  low-confidence subclass falls back to the class schema, so the rule needs a fallback.
- **Tuning leakage (row 3).** The lists were chosen from dev gold candidate labels. Replay and tune
  on dev and calibration documents only; held-out stays unseen (the `judge_policy.py` precedent refuses
  held-out).
- **Simulated evidence (rows 8, 30, 43).** A mock run echoes labels or never reaches the model. Park
  rates from mock runs are not evidence; label them so.
- **Park-rate cost.** Parked documents leave the scored archive, so the denominator changes (row 22).
  Report scored n and review rate per class beside every metric.
- **Weak spots in the lists.** `document_name` is 83% in the weakest contract subclass, so expect
  about 17% parks there; measure per subclass before adopting.

### Conventions for a new hotfix (all required in the same change)

- ID: next free vendor hotfix is **HF-052** (`HF-050`-`HF-051` are reserved, open, for the cost-fixes
  PR). Add the row to `docs/vendor-hotfixes.md`, the range to `docs/numbering-reservations.md`, a
  CHANGELOG entry and the upstream issue link. `tests/test_docs_drift.py` checks the IDs and the
  "next free" line.
- Target fingerprint (sha256 of the routing function) recorded in every run lock; stale makes
  preflight fail. Run `python scripts/check_hotfixes.py` before a campaign checkpoint.
- Default **off**; vendored code under `vendor/` is never edited.
- A new failure class gets a new `docs/critical-regressions.md` row (the next is **45**) in the same
  PR, naming its guard. The PR body names the guard for each touched row (template: Summary, Changes,
  Validation, Critical regressions, Docs, Risks / follow-ups).
- Work is tracked on the `SAND-*` board in `governance/TASKS.md`, not `DMR-*`. Allocate a card first.
- Do not run, resume or fund anything: preflight, then the human initials gate (`sandbox run start
  --initials`), with `job.max_wall_seconds` and `job.api_cost_cap_usd` set (SAND-089).
- Validate this plan's instruction facts again at each milestone (`docs/agent-instruction-maintenance.md`).

### "Latest settings" the new hotfix must be built and tested against

The newest settings on `main`, which the comparison arm should inherit rather than redefine:

- Label cut **`9.3.1-rc.17`** pinned in `config/staged_overlays.yaml`; all eight production slices use it.
  Re-measure the critical lists' presence rates against rc.17, not the base v9.3 coverage.
- `confidence.by_class` in `slice-0100.yaml`: per-class `high` / `sorter_high`, `caveat_acceptance_parks: true`
  (HF-034), insurance `archive_min_extraction_confidence: 0.96` with `archive_floor_model: qwen/qwen3.7-flash` (HF-035),
  merger `arbiter_retry_max`/`judge_max_passes`.
- `job`: `governor` (HF-018) call budgets, `long_document_head: true` (HF-032/033), `schema_guide: true`,
  `blind_routing: true`, `max_wall_seconds` and `api_cost_cap_usd`.
- Prompts: `contracts_specialist_condensed_v4` (candidate, unmeasured), corporate `condensed_v1`,
  correspondence `condensed_v3`, insurance `condensed_v3`.
- Default-off cost switches `confidence.schema_error_detail`, `judge_length_reask` and
  `park_below_floor_after_reread` (HF-047-HF-049) are in no spec yet. If the new arm turns any on, it
  must say so; HF-049 in particular also parks under-floor insurance claims and would interact.
- Reviewer: Decisions-API `openai/gpt-6-luna-decisions`, `reviewer_decisions_v2`, class cutoffs.

If the checkout used for a run is older than `main` (a stale-checkout run needs
`SANDBOX_ALLOW_STALE_CHECKOUT=1`), the hotfix set in its lock differs from this list; check the lock
before comparing arms.

## Open items

1. Confirm or edit the critical lists above.
2. Does the literal `"unknown"` count as missing?
3. Does a documented absence in the gold labels ever excuse a missing critical field?
4. Which class goes first (insurance and correspondence have the strongest presence evidence).
5. Pick the coder (opencode or Claude) once the lists are approved.

Known issue seen while drafting: `scripts/label_eda.py coverage` raises `OverflowError` on Windows at
`src/mailroom_sandbox/label_eda.py:117` (`csv.field_size_limit(sys.maxsize)`). Not touched here.
