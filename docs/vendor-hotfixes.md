# Vendor hotfixes

`vendor/` holds byte-identical snapshots of the pinned family repos (`tests/test_vendor_drift.py`),
so it is never edited. A pipeline fix an experiment needs before llm-mailroom ships it lives in
[`src/mailroom_sandbox/vendor_hotfixes.py`](../src/mailroom_sandbox/vendor_hotfixes.py): each
hotfix wraps one vendored function at activation, and every run that starts from this checkout
gets it. Scoring corrections have their own fingerprinted, dual-reported layer in
[scoring-hotfixes.md](scoring-hotfixes.md). The combined conditions are in the
[campaign contract](EXPERIMENT-CAMPAIGN-CONTRACT.md).

## How a hotfix stays honest

- **Bound to the code it fixes.** A hotfix records the sha256 of the target's source. After a
  vendor refresh changes that function, the hotfix is not installed (`stale`) and
  `sandbox run preflight` fails on the `vendor_hotfixes` check until it is re-validated against
  the new code or retired.
- **Recorded in every run lock.** `vendor_hotfixes` in `run.lock.json` holds the module sha256
  and each fix's id and target fingerprint. A resume refuses a lock whose hotfix set differs;
  locks from before the layer carry no key. Preflight resumes such a lock only while it has no
  checkpoint (a checkpoint would mix scoring bases), and a direct run refuses one whose work has
  started. The process that executes the
  run (locally, or the Modal job worker from its deployed image) re-checks at run start
  (`runner.verify_locked_hotfixes`): it refuses a hotfix set other than the lock's, or a hotfix
  that is not in effect there, so a worker deployed from older code never runs a locked job.
- **Tracked upstream.** Each hotfix names the llm-mailroom issue or PR that will make it
  unnecessary. When the fix is vendored, the fingerprint no longer matches: delete the hotfix,
  its tests and this table row in the same change as the vendor refresh.

## Active hotfixes

Run `python scripts/check_hotfixes.py` before a campaign checkpoint. Required fixes marked
`unavailable` now fail alongside stale fixes. HF-005 is optional only where the watcher is
not installed; `--require-watcher` requires it to be applied. G0 invokes this combined
pipeline/scoring check, and run execution still verifies the locked identities.

| Id | Target | Fix | Upstream |
| --- | --- | --- | --- |
| HF-001 | `langchain_agents.doc_inventories.enrich_extraction` | A null corporate `record_type` is filled from every corporate subclass through Dojo's subclass → `record_type` map. Upstream fills it only for the five Hub tokens, so indenture, board_resolution, officer_certificate, subsidiary_list, charter_amendment and certificate_of_formation left it null. | [Exios66/llm-mailroom#313](https://github.com/Exios66/llm-mailroom/issues/313) |
| HF-002 | `agents.judge.CompletenessJudge.judge_completeness` | A completeness-judge parse failure is asked once more (the same vendored method, same arguments). A second parse failure raises instead of returning a real "incomplete 0.0" verdict, so the graph takes its judge-error path (human review, counted by the gate) instead of sending the document to the arbiter as if it were judged incomplete. Only the parse-failure answer is re-asked: a transport error is not caught here (HF-012 bounds those), and a parsed answer, however low, is the verdict. A re-ask is recorded as `judge_reasks` on the run item. Since phase 2 (L3) the re-ask is not the same request: its user message ends with a repair note (`JUDGE_REPAIR_NOTE`: the reply could not be read as the required JSON object, reply with only that object) followed by the first 1,000 characters of the reply that failed, so the model sees what went wrong. | [Exios66/llm-mailroom#315](https://github.com/Exios66/llm-mailroom/issues/315) |
| HF-003 | `agents.intake.IntakeAgent.intake_run` | A single-window intake `cleaned_text` replaces the document only when it keeps 90% of its length and its words: aligned in order, no run of 8 or more source words and no more than 5% of them may be lost, so a reply that drops a clause is refused even at full length. Context fit reads a long document in one window while intake's output allowance stays ~2k tokens, and the graph replaces the whole document with any accepted cleaned text. With HF-016 installed the prompt no longer asks for a clean, so this guard is latent: it stays as a backstop for a model that returns `cleaned_text` anyway. | [Exios66/llm-mailroom#316](https://github.com/Exios66/llm-mailroom/issues/316) |
| HF-004 | `pipeline.limits.record_usage` | Every returned chat call is priced against the run's `job.api_cost_cap_usd` as it returns (`job/call_guard.py`). The provider-pin wrappers refuse the next OpenRouter call once the cap or the per-document call ceiling is reached (40 for `pipeline`, 16 otherwise). Each guarded request (OpenRouter chat, LangChain and Decisions) first reserves its worst-case cost (its text at 0.25 tokens per character, its output cap or 4096 tokens), and a request whose estimate would pass the cap with every reservation in flight is refused before it goes out. A request is settled when it ends: a success keeps its worst-case cost against the cap until this wrapper prices the returned usage, a provider rejection (HTTP 4xx) or a request that never connected is released, and a timeout, a 5xx or a dropped response is charged at its reservation in the same step that drops it (kept as `api_unreported_charge`, so a resume counts it). A held success waits in its document's queue, which the threads LangChain and LangGraph start for that document share, so it is priced wherever the agent records the usage; one nothing prices is released when the document ends. Outside a document only the chat-completions and Decisions transports hold a success, since they price on the sending thread. A reply with no usage block is released, as this wrapper never prices it, and a length re-sample's discarded reply is priced where it is dropped. Spend therefore stops at the cap, within the size estimate's error; a document the guard cut short becomes an error row, never a score. A Decisions response is priced once, in the Decisions transport; while HF-004 is installed the usage accumulator is the unwrapped function, so that response is not priced again. Isolated `sorter_reviewer` and `extraction_gate` rows enter that document scope and use the default ceiling of 16. The R01 smoke's two merger agreements ran ~140 calls past the between-document check. | [Exios66/llm-mailroom#317](https://github.com/Exios66/llm-mailroom/issues/317) |
| HF-005 | `pipeline.watcher._DispatchPool.submit` | Backpressure. The watcher queues an inbox file for a worker slot only while the in-memory dispatch queue and `processing/` (and `review/`, when limited) are below their `MAILROOM_MAX_QUEUE_DEPTH_<STAGE>` limits (`mailroom_sandbox.backpressure`). Over a limit the file stays in `inbox/` and the next 1-second rescan offers it again, so intake slows and nothing is dropped. Upstream queued every inbox file with no bound. | [Exios66/llm-mailroom#318](https://github.com/Exios66/llm-mailroom/issues/318) |
| HF-006 | `langchain_agents.specialist_agents._SpecialistBase._confidence_missing` | Preserve an explicit numeric `0.0` in single and chunked extraction. Only missing confidence receives the existing evidence-derived fallback; a zero-confidence window cannot be lifted by that fallback. | [Exios66/llm-mailroom#279](https://github.com/Exios66/llm-mailroom/issues/279) |
| HF-007 | `graph.routing.judge_gate` | A confidence at or above `judge_band_high` still reaches the judge, unless the run's locked `confidence` sets `judge_above_band: false` for that class (globally or under `by_class`, with an explicit `judge_band_high` beside it); that class then judges only below its band. `MAILROOM_JUDGE_VERIFY=off` still disables the lane and `MAILROOM_JUDGE_HIGH_BAND=off` still restores the vendored band everywhere (preflight refuses both). The API cap still bounds spend. | [Exios66/llm-mailroom#278](https://github.com/Exios66/llm-mailroom/issues/278) |
| HF-008 | `langchain_agents.specialist_agents.merge_chunk_windows` | Records each surviving window's confidence on `_window_confidences` and its character length on `_window_lengths`. The merged confidence stays the vendored minimum (the old max-confidence merge is already gone). Scoring ignores the underscore key. | [Exios66/llm-mailroom#255](https://github.com/Exios66/llm-mailroom/issues/255) |
| HF-009 | `graph.build_graph._run_chunked_extraction` | An API-routed specialist (OpenRouter or any hosted provider) reads the whole document in one `extract` call and never chunks. A document longer than its input budget fails with `WholeDocumentTooLong`, which the extract node records as a parse failure and sends to review, so it is never chunked or silently truncated. Context fit sizes that budget to the model's context. Modal, vLLM and other self-hosted routes keep the vendored chunking for models whose context cannot hold the document. | [Exios66/llm-mailroom#319](https://github.com/Exios66/llm-mailroom/issues/319) |
| HF-010 | `agents.intake.sliding_windows` | When an API-routed sorter or intake would need more than one window for a document, the read fails with `WholeDocumentTooLong` instead. The sorter failure takes the graph's review path; intake fails soft and the deterministic clerk output stays. Calls from Modal, vLLM or other self-hosted routes, and calls from no agent, keep the vendored windows. | [Exios66/llm-mailroom#319](https://github.com/Exios66/llm-mailroom/issues/319) |
| HF-011 | `graph.routing.after_judge` (also bound to `after_arbiter`) | With `confidence.judge_exhausted_to_arbiter: true` (the overlay default), two `graph.route_spec` rules: a `partial` verdict on the last judge pass goes to the arbiter for a final ruling instead of straight to a person, unless `after_arbiter` would park it anyway (extraction still unsure, or an unadjudicated conflict, and HF-014 would not archive the acceptance), so no call is spent on a foregone park; and the arbiter cannot order a re-extraction once the judge passes are spent, because that retry could not be judged. `accept_with_caveats` archives through the vendored checks; anything else parks with the `judge_partial` cause. `incomplete`, judge errors and transient errors keep the vendored routes. The router itself is unchanged: `route_spec` binds routers at import, so its rule registry is the hook. Without the key both rules are inert. | [Exios66/llm-mailroom#320](https://github.com/Exios66/llm-mailroom/issues/320) |
| HF-012 | `graph.routing._transient_decision` | `confidence.transient_retry_max`, when set, is the number of times a node re-runs after a transient provider error (overlay: 1). `retry_chat_completion` already retries inside each call (5 attempts plus the SDK's own), so the vendored two node-level re-runs repeated whole extractions and judge passes. Unset keeps the vendored budget; counters and the `transient_exhausted` cause are unchanged. | [Exios66/llm-mailroom#320](https://github.com/Exios66/llm-mailroom/issues/320) |
| HF-013 | `agents.judge.CompletenessJudge.judge_extraction_correctness` | An accuracy-judge parse failure raises `JudgeParseError` instead of returning "inaccurate 0.0". That answer used to turn a `complete` completeness verdict into `incomplete`, so a judge that never reached a verdict spent an arbiter call, a re-extraction and a second judge pass. The graph now takes the judge-error path HF-002 uses: `judge_verdict` `judge_error`, human review, counted by the gate. A parsed answer, however low, is unchanged. Like HF-002, it asks the judge once more after a parse failure and raises only when the second answer fails to parse too. Since phase 2 (L3) the re-ask is not the same request: its user message ends with a repair note (`JUDGE_REPAIR_NOTE`: the reply could not be read as the required JSON object, reply with only that object) followed by the first 1,000 characters of the reply that failed, so the model sees what went wrong. | to file (J-8) |
| HF-014 | `graph.routing.after_arbiter` (also bound to `_extraction_still_unsure`, `_unadjudicated_conflict`, `_chunks_lost`) | With `confidence.arbiter_full_source: true` (the overlay default) on a context-fitted route, a `graph.route_spec` rule after HF-011's: an arbiter `accept_with_caveats` goes to `compile_report` and archive instead of human review when the arbiter read the whole source and the extraction confidence reaches `confidence.arbiter_full_source_min_confidence` (a number in [0, 1]; unset, the class's own `low` band, by-class overrides included, read as routing reads it). A missing or non-numeric confidence never reaches it, and the judge verdict is not gated. Because the vendored route already archives an acceptance at or above `low`, HF-014 changes no route at the default floor; a run that sets the floor lower (e.g. 0.5) lets the arbiter's whole-source ruling count down to it. The floor can only lower the bar: HF-014 turns a park into an archive and never the reverse, so a floor above the class `low` is a silent no-op (the vendored route still archives an acceptance at or above `low`; `tests/test_arbiter_floor_route_differential.py` pins zero route changes at 0.95). Reading the whole source means the arbiter window was widened by context fit, `doc_text` fits in it, no chunked window was lost and no matter conflict is unadjudicated. The vendored route parks every acceptance whose extraction is still unsure (confidence under the class `low` band, no source-verified judge verdict); on a 16k-excerpt route that park guards against an arbiter that saw a fraction of the document, so Modal/vLLM and local routes keep it. Every caveat-accepted archive carries an `arbiter_caveats` marker on the run item (`decision`, `reasoning`, `judge_verdict`, `whole_source`, and `hf014` when the vendored route would have parked it); the gate report counts them, `floor_digest.json` carries them (`caveats` per document, `caveat_archives` per run; the floor viewer does not render them yet), and they are scored like any other archive. HF-011's skip check uses the same rule. | to file (J-9) |
| HF-015 | `agents.arbiter.ArbiterAgent.arbitrate` (also bound to `graph.build_graph.arbiter_node`) | With the same key on a context-fitted route, an arbiter call with no re-extraction budget left (HF-011's last judge pass spent, or `arbiter_retry_count` at `arbiter_retry_max`) is a final ruling: `retry_extraction` is dropped from the decision enum and the request says why, so the model chooses between `accept_with_caveats` and `human_review`. An answer that still names a retry (a provider that ignores the schema) becomes `human_review` with its own reason instead of the stale "ordered re-extraction" one. It finds the graph state from its `arbiter_node` caller, whose source is pinned by `also`, so a vendored change to that node makes HF-015 stale; called from anywhere else it is the vendored request. Every other call, and every Modal/vLLM or local call, is unchanged. | to file (J-10) |
| HF-016 | `agents.intake.IntakeAgent.system_prompt` (also swaps `agents.intake.INTAKE_SCHEMA` and wraps `agents.intake.validate_intake`) | Intake returns triage and a short section map only. The prompt the agent serves has its CLEAN block replaced by "set `cleaned_text` to null" (the rewrite runs on the served text, so a Langfuse-managed or locally overridden prompt gets it too; a text with no CLEAN block loses any line asking for the full or repaired `cleaned_text` and gets an explicit override appended), and the schema sent with every call drops `cleaned_text`. The prompt's "at most 40 sections" becomes "at most 12" (a served prompt that states another limit, or none, is capped too; the swapped schema copy gets `maxItems` 12 only if the sections array carries one, and the vendored schema carries none). Because a model can ignore the instruction, a wrapper on `validate_intake` (the one seam every reply passes through before the graph builds `prep["cleaned"]`) sets `cleaned_text` to None unconditionally and records `clean_refused` when it dropped a non-empty one, so a returned clean with an altered number or appended text never becomes the working text (a multi-window read never uses a clean, and records no refusal). HF-017 wraps the same function; the two are independent and install in the same order every time (HF-016 inside HF-017), one wrapper each however often hotfixes are applied or the module is reloaded. Upstream asks a messy document's model to re-emit the whole text, but intake's output allowance is 2,048 tokens, so a messy document of more than roughly 2-3k characters (estimated; it depends on the size of the section map) was cut off mid-JSON: the triage, the section map and the clean were lost and the input was still paid. The 40-section map was estimated at 1.9k to 2.5k tokens on its own; a 12-section reply with triage is estimated at 0.7k to 0.9k (JSON characters over 2.4 to 3.2 characters per token, not a tokenizer count), so a cut-off is much less likely, not impossible; intake's `max_tokens` is unchanged. A document's working text is now always the deterministic clerk output. HF-003 stays installed behind the null clean and is latent. If the vendored prompt's CLEAN block or its "at most 40 sections" limit, or the schema's `cleaned_text`, moves, the hotfix is reported `stale` and preflight fails. | upstream issue to be filed (J-11) |
| HF-017 | `agents.intake.validate_intake` (also wraps `agents.intake.format_intake_prior` and `agents.intake._merge_triage`) | A failed intake read has no triage, so the sorter gets no prior. A reply with a parse error, no `triage` object or no `primary_doc_class` (a cut-off JSON, prose, a JSON list) used to become a truthy triage of `unknown`, confidence 0.0 and no gist, which `format_intake_prior` fed to the sorter as an advisory read. It is now an empty triage and `format_intake_prior` returns "". `_merge_triage` also drops empty reads before it merges, so a failed window never hides another window's honest `unknown` read (upstream's all-unknown fallback was `reads[0]`). A model that answers `unknown` with a gist is a real read and keeps its prior. The prior's `subclass:` line is printed only for a token in the sorter's catalog for that primary class (`valid_sorter_subclasses`); an invented subtype is dropped, and so is any subclass for a class with no catalog. | upstream issue to be filed (J-12) |
| HF-018 | `graph.route_spec.decide_route` | The loop governor (phase 2). With `job.governor` set, every conditional route's final answer (after the base router and every registered rule, HF-011 and HF-014 included) passes `governor.govern`. A route that would add a round (`retry_classify`, `retry_extract`, `arbiter`, `boss_escalation`; a node re-run for a transient error is not a round, a second re-extraction is) is stopped, first match wins: `boss_repeat` (a second boss entry), `retry_budget` (3 counted rounds per document; an arbiter ruling on an extraction the judge has not passed is not a counted round, while call and spend budgets still stop that ruling except in judge mode correct, where the pass-through arbiter makes no model call and returns before those checks; in that mode any arbiter proposal returns before the counter, so a ruling after the judge has passed is not counted either), `call_budget` (30 model calls, mergers 36, below the hard ceiling of 40), `spend_budget` (off unless `spend_usd` is set). A stopped document goes to `human_review`, or to `compile_report` (`archive_with_caveats`) when its latest recorded extraction attempt has a `complete` judge verdict and the vendored judge tail's archive guards hold (`routing._extraction_still_unsure` and `routing._unadjudicated_conflict` are both false, and the extraction is not under its class's HF-035 archive floor); a stopped boss entry is never archived (the vendored `judge_findings` holds the judge's reasoning, so it is not read). The first stop is recorded as `governor_stop` on the result (reason, outcome, node, proposed route, calls, retries, spend). L2: with `sorter_ceiling` set, a classify retry at or above it goes to `review_classify` instead (counted under `governor_skips`, not a round). Off, or outside a document scope, the route is unchanged. Counters live in the call guard's document scope, never in graph state. | sandbox-only (upstream issue to be filed with the pilot's results) |
| HF-019 | `graph.build_graph._detect_conflict` (also pins `_fetch_matter_context`) | L4. With `job.governor` and `link_duplicates` on, a matter conflict whose every compared archived row (same class or none, another document, with extracted data) is the same file (`file_sha256`) or a near copy (word 5-shingle Jaccard at or above `near_duplicate_jaccard`, 0.9, and every archived value that differs from the new extraction appears in the new text, so template siblings with other parties or dates still conflict) is recorded as `duplicate_of` (`doc_id`, `kind` exact or near, `similarity`) and reported as no conflict, so it does not spend a boss entry. One non-duplicate row keeps the conflict, and a failure here keeps the original answer. The near-copy index is in-process and per run (reset on activation), a 256-hash bottom-k sketch per document, so near matches are found only among documents this process has seen; the estimate is exact for short documents and has about 0.02 noise near the threshold on long ones. | upstream issue to be filed (a re-ingested document reads as a matter conflict) |
| HF-020 | `agents.corporate_records_specialist.CorporateRecordsSpecialist.extract` | Compose a dedicated corporate request from the observed sorter subclass and pinned Dojo schema, retaining transport confidence and validating the response. No observed subclass uses the explicit core-only schema; unknown explicit subclasses are refused. With `confidence.specialist_field_definitions: true` (strict boolean, global or per class; overlay default on for new locks, off for historical ones) the request describes each factual field: an applicable core field with the vendored (or schema-guide) text, an extension field with the Dojo registry's `description` and `where`; keys, types and requirements are unchanged. The registry schema has no descriptions, so the specialist had extracted every field from its name alone. | [Exios66/llm-mailroom#322](https://github.com/Exios66/llm-mailroom/issues/322) |
| HF-021 | `langchain_agents.specialist_agents.CorporateRecordsSpecialist.extract` | Use the same subclass contract on the LangChain single-window path, preserving entity output and usage metadata without shared per-document schema mutation. `confidence.specialist_field_definitions` describes the request's fields as in HF-020. | [Exios66/llm-mailroom#322](https://github.com/Exios66/llm-mailroom/issues/322) |
| HF-022 | `langchain_agents.specialist_agents.CorporateRecordsSpecialist.extract_chunked` | Use the subclass contract in every chunk and preserve the existing merge and confidence behavior. | [Exios66/llm-mailroom#322](https://github.com/Exios66/llm-mailroom/issues/322) |
| HF-023 | `graph.build_graph._instantiate_specialist` (also wraps `_build_handoff_context`; pins it, `extract_node`, `_run_chunked_extraction` and `retry_extract_node`) | X1. With `job.subclass_schemas` on (every pipeline run), the handoff wrapper picks the schema for the document's predicted subclass from `config/extraction/subclass_extraction_fields.json` (`subclass_extraction.choose_schema`), and the instantiate wrapper gives that extraction's one specialist instance an instance-level `_call_structured`, which sends the chosen schema in place of the class schema object. That covers every chunk window and never reaches another agent or document; the class method (read-range observer, sampling) still runs underneath. An unknown, `other` or unlisted subclass, or a class confidence below the `low` band, keeps the class schema, and so does a corporate specialist whose `extract` another hotfix wraps (that hotfix composes its own schema). For a class with sandbox schema extensions (merger `agreement_date`), the set-up also records which of them the chosen schema asks for (`schema_extensions_requested` in the document's call-guard scope, empty on a fallback); `eval/runners` stores it on the pipeline result, where SHF-025 reads it. Off, both wrappers pass through. It stacks with other `_build_handoff_context` wrappers in either order (`functools.wraps` carries each marker). | upstream issue to be filed (every subclass is asked for the whole class schema, including fields the Dojo marks not applicable); the merger `agreement_date` extension it adds: [Exios66/llm-mailroom#323](https://github.com/Exios66/llm-mailroom/issues/323) |
| HF-024 | `graph.build_graph._clean_fields_for_judge` (also wraps `agents.judge.CompletenessJudge._field_list`; pins it, `judge_verify_node`, `arbiter_node` and `_retry_handoff_summary`) | X1, review side. When HF-023 sent a document's extraction a narrowed schema, the fields the judge, the arbiter and the retry summary see, and the judge's expected-field list, are the ones that extraction was asked for: the dropped fields are left out and the added ones listed. The choice is kept in the document's call-guard scope, so it holds for every judge pass and arbiter call, and a later fallback extraction (unknown subclass, low confidence) restores the class fields. Off, both wrappers pass through. | upstream issue to be filed (the judge expects every class field, including fields the extraction was not asked for) |
| HF-025 | `graph.build_graph.judge_verify_node` (pins `graph.routing.after_judge` and `agents.judge.CompletenessJudge.judge_completeness`) | Phase 4 record. With a `judge:` section, every judge pass that rules (not a skip or a transient error) is recorded in the document's call-guard scope as `judge_rulings` (pass, mode, ruling, score, reason, fixes, retry and wrong fields, model), with `before_judge`, the first pass's cleaned extraction; `eval.runners._run_pipeline_doc` copies both into the result. `mode: verify` leaves the vendored judge unchanged. `mode: correct` replaces the completeness and accuracy calls with one ruling (`correcting_judge.rule`): the whole document first, then the extraction's requested fields; accept, retry named fields, or a person. Only fixes whose quote is in the document and supports the value (`judge_fixes.verify_fix`) are written; a wrong field with no verified fix is retried on the first ruling and sent to a person on the second; a prompt over the model's context is `judge_input_too_long` (no call); a reply that fails to parse after one re-ask is `judge_error`. Without the section the node is the vendored one and nothing is recorded. | sandbox-only (phase 4 correcting judge; upstream issue to be filed with the pilot's results) |
| HF-026 | `graph.build_graph.arbiter_node` (pins `graph.routing.after_arbiter`) | Phase 4. With `judge: mode: correct` the arbiter makes no model call: the judge's last recorded ruling becomes the arbiter's decision (`retry_extraction` with the named fields and `arbiter_retry_count` + 1, `accept_with_caveats`, or `human_review` with the judge's reason), which the vendored `after_arbiter` routes. The loop governor does not count this pass-through as a round. Verify mode and no section run the vendored arbiter. | sandbox-only (phase 4 correcting judge; upstream issue to be filed with the pilot's results) |
| HF-027 | `graph.build_graph.retry_extract_node` (also wraps `_enrich_contract_result`; pins it and `graph.routing.after_retry_extraction_gated`; route rule `HF-027:judge_retry_rejudges` on `retry_extract`) | Phase 4. With `judge: mode: correct`, a judge-ordered re-extraction sends the specialist the chosen schema restricted to the named fields (`subclass_extraction.fields_only`) and merges its answer into the previous extraction before the guard, conflict check and attempt history run, so of the extraction fields only the named ones change (the re-read's own metadata, such as confidence, reasoning and the guardrail marks, is the fresh one); the judge still reviews the whole extraction. The route rule sends a reviewable re-read back to the judge for its second, final ruling. A re-read that failed (parse error, guardrail failure, unsupported or schema-invalid result) goes to human review without a second ruling, and a transient self-loop or a Boss conflict keeps the router's answer. Any other retry is the vendored node. | sandbox-only (phase 4 correcting judge; upstream issue to be filed with the pilot's results) |
| HF-028 | `graph.build_graph.extract_node` (also pins `retry_extract_node` and `_build_handoff_context`) | The sorter line in the specialist handoff stays, and the instruction to extract "accordingly" becomes an instruction to check it. A wrong class is explicit: confidence 0, the class's fields left null, and `reasoning` set to `specialist_handoff_refusal`. That answer is marked on `extraction_guardrail` and routed to human review instead of `retry_extract`. A confidence of 0 without that reasoning means no fields were found and keeps the retry and the judge. A parse failure and a missing specialist are not refusals. A type field the specialist left empty (`record_type`, `communication_type`, `claim_type`, `cuad_family`) is not filled from the sorter subclass, at any confidence. HF-001's corporate map still runs underneath and this layer removes the fill, except on an isolated specialist run with `specialist_subclass: gold`, which asks derived fields to copy the labeled subclass. A value the specialist set keeps its canonical form, so a `pde` claim line stays `health`. `cms_source_table` stays derived except on an explicit refusal. The contract inventory no longer says the family matches the sorter. The mock client treats the rewritten handoff as the specialist and returns the schema-filtered oracle. | upstream issue to be filed (a specialist follows a wrong sorter handoff and is called again) |
| HF-029 | `graph.build_graph._enrich_contract_result` (installed after HF-027, so it runs first; pins `extract_node`, `retry_extract_node`, the vendored evidence test `langchain_agents.specialist_agents._item_support`, `_evidence_fragments`, `_fold`, `_contains_evidence` and `pipeline.guards._has_substantive_content`) | Phase 5 part 1. With `job.evidence_check: true`, a one-call read's `cuad_clauses` and `claim_checklist` items (`"<Category>: <quoted span>"`; the vendored evidence fields `action_items` and `denial_reasons` are summaries and are not checked) are checked against the whole document with the vendored single-window evidence test. A string item is dropped only when it has a checkable quote and neither it nor a reasoning quote for its field is in the document; evidenced, unverifiable and non-string items stay. Drops are recorded under `_evidence_dropped`. A chunked read keeps its merge policy, and a parse error or a missing document text is left alone. A drop that would leave no substantive content is skipped (`_evidence_skipped: "would_empty"`), so the check never fails a read or adds a retry; on a field-only retry (HF-027) the carried-over fields count for that rule and keep their part of the previous drop record. An error inside the check is logged and the read passes through unfiltered. Off by default. | sandbox-only (phase 5 evidence check; upstream issue to be filed with the replay's results) |
| HF-030 | `agents.merger_agreement_specialist.MergerAgreementSpecialist.extract` (the inherited `_SpecialistBase.extract`, set on the merger class only; pins `_SpecialistBase.extract_chunked`, `BaseAgent._call_structured` and `graph.build_graph._run_chunked_extraction`) | Phase 5 part 2. With `job.merger` set, the merger specialist's one whole-document read is followed by reads that send only located sections (`mailroom_sandbox.merger_sections`), never the whole agreement. `question_groups`: up to three MAUD question-group reads (`job.merger.groups`), each with a `maud_clauses`-only schema whose items are the group's valid `"<Question>: <answer>"` lines (an unconstrained list after a schema rejection, validated with the Dojo's `parse_maud_clause`). The owning read's valid answer wins, then the main read's; a question with no valid answer anywhere keeps the main read's lines. Entity fields always come from the main read. `gap_retry`: one gap retry for invalid answers, unanswered near-universal questions and empty required entity fields valid for the subclass, from their sections only (a second model call if the constrained schema is rejected), merged into empty fields and unanswered questions only. Without `gap_retry`, `subclass_fields` asks the consideration amount the subclass schema dropped in one small call when the read's `merger_consideration` disagrees with the sorter. A question or field whose section is not found is recorded (`_maud_section_missed`, `_merger_reads.targets.unlocated`) and keeps the main read's answer; a failed extra read is recorded (`_maud_group_failed`, `_merger_reads.retry_failed`) and never fails the document. Calls and characters sent per extra read are under `_merger_reads` (usage stays under `merger_agreement_specialist`). A multi-window read and a parse error pass through. With `question_groups` on: a correct-mode field retry (HF-027) that names `maud_clauses` re-asks only the MAUD questions the ruling names (in a `maud_clauses` fix or its reason; every question when it names none) from their sections, one call per owning read, and every other line keeps its previous value (other named fields keep HF-027's field-only read); and the route rule `HF-030:merger_judge_off`, first on `extract` and `retry_extract`, sends a merger whose `judge_max_passes` is 0 on the vendored no-judge route (`compile_report` in band, `human_review` where the router asks for the judge after the retries), because the vendored routers judge it at 0 passes. Off by default. | sandbox-only (phase 5 part 2 merger reads; upstream issue to be filed with the merger arm's results) |
| HF-032 | `agents.sorter.SorterAgent.classify_json` (pins HF-010's `agents.intake.sliding_windows`) | Phase 5 part 2. With `job.long_document_head: true`, an API-routed sorter read of a document over 150,000 characters (`merger_reads.HEAD_THRESHOLD`) is sent the first 120,000 and the last 8,000 characters, joined by the line `[… <n> characters of the document omitted …]`, in one window, instead of the whole text (or HF-010's `WholeDocumentTooLong` over the budget). The read is recorded as `head_read` (`agent`, `chars_sent`, `doc_chars`) in the log and the document's run item. A self-hosted route, a document at or under the threshold and the switch off keep the vendored read; HF-010 still refuses every multi-window API read this does not cover. Applies to every class (the sorter runs before the class is known); extraction reads stay whole. Off by default. | sandbox-only (phase 5 part 2 head reads; upstream issue to be filed with the sorter arms' results) |
| HF-033 | `agents.intake.IntakeAgent.intake_run` (installed over HF-003 on the same method, so it runs first; pins `sliding_windows`) | Phase 5 part 2. With `job.long_document_head: true`, an API-routed intake read of a document over 150,000 characters reads its first 40,000 characters only. A head read never replaces the document: its `cleaned` text and `clean_stats` are dropped (`changed: false`, `clean_refused: "head_read"`), so only the advisory triage prior and the section counts are kept. Recorded as `head_read` like HF-032. Off by default. | sandbox-only (phase 5 part 2 head reads; upstream issue to be filed with the sorter arms' results) |
| HF-034 | `graph.routing.after_arbiter` (installed over HF-014 on the same router) | With `confidence.caveat_acceptance_parks: true` on a class (set under `by_class`), a `graph.route_spec` rule after HF-011's and HF-014's turns an arbiter `accept_with_caveats` that would archive (`compile_report`) into `human_review`; HF-014 no longer archives that class's acceptances at a lowered floor, and HF-011 no longer asks the arbiter on a last `partial` pass (its acceptance would park, so the call is skipped). `retry_extraction` and `human_review` rulings, `complete` verdicts and every other class keep their routes. For a class whose self-reported extraction confidence does not separate good from bad extractions: on the rc.11 live smokes (qwen3.7-flash) 14 of 15 caveat archives on contracts, correspondence and insurance claims scored under 0.90, against 3 of 3 right on corporate records. Off by default. | sandbox-only (rc.11 live smokes; upstream issue to be filed with the 50-document results) |
| HF-035 | `graph.routing.after_extraction` (also fingerprints `after_retry_extraction`) | With `confidence.by_class.<class>.archive_min_extraction_confidence` set (per class only; a top-level value is refused), a `graph.route_spec` rule on `extract`, `retry_extract`, `judge_verify`, `arbiter` and `boss_escalation` keeps an extraction under the floor (or with no confidence) out of the archive. On the extraction nodes, while the class's `retry_max` allows, a `compile_report` or `judge_verify` proposal under the floor becomes `retry_extract`: a `complete` verdict could not archive it, so the re-read comes before the judge. With the budget spent the judge lane runs as before, and any `compile_report` proposal under the floor, including one after a judge, arbiter or boss ruling, becomes `human_review`. On `retry_extract` a re-read HF-027 owes a correct-mode judge ruling keeps that ruling. HF-014 does not archive under the floor, HF-011 skips the arbiter call whose acceptance would park, and an HF-018 governor stop goes to a person instead of the archive. Unlike raising `low`, it leaves classification routing (which reads the same `low`) unchanged. The rules sit ahead of any `decision_point:*` slot rule. A self-reported confidence scale is the model's own, so the floor needs `archive_floor_model` beside it: the spec and preflight (after `--model`, `--agent-model` and `--agent-route` overrides) refuse a run whose specialist for that class is another model. For a class whose self-reported confidence separates good from bad extractions above its `low` band: on seven OpenRouter flash runs (dev and calibration documents), 6 of 9 insurance archives at 0.95 scored under 0.90, against 3 of 45 at 0.97 or 1.0. The production slices set 0.96 on insurance claims only, for `qwen/qwen3.7-flash`. Off by default. | sandbox-only (rc.11/rc.13 live-smoke calibration; upstream issue to be filed with the next slice) |
| HF-036 | `pipeline.reconsideration.collect_review_causes` | Companion of HF-035. `human_review_node` derives a park's reason from state, not from the route, so a document HF-035 parked after a `complete` judge verdict (confidence under the floor but above `low`) had no review cause. With HF-035's rules registered, a document under its class's floor carries the `below_archive_floor` cause beside any other; the gate counts it as an extraction cause. A document that never reached extraction (no attempt history, extracted data or confidence, e.g. a park at the classification arbiter) gets no floor cause. | sandbox-only (companion of HF-035) |
| HF-037 | `pipeline.config.get_confidence_thresholds` (rebound in `graph.routing` and `graph.build_graph`; fingerprints the twelve vendored callers it splits) | One class `high` was the sorter's auto-accept bar, the reviewer's agree/override bar (`review_classify_node`, `after_review_classify`) and the classification arbiter's default cutoff, and one `low` was both the sorter's and the extraction's floor, so calibrating one node moved the others. `sorter_high`, `sorter_low`, `reviewer_high`, `arbiter_high` and `extraction_low` (global or per class) pin one node's band; an unset key falls back to the shared `high` / `low`. The node is the calling function (`_THRESHOLD_NODES`); any other caller gets the shared bands unchanged. A reviewer `by_class.<class>.arbiter_cutoff` still wins over `arbiter_high`. Overlay default since 2026-12-01: `confidence.by_class.insurance_claim.arbiter_high: 0.95`, because the class high (0.98) sat above the classification arbiter's stated ceiling (0.95) and parked 55 correctly sorted claims in the recorded runs. | sandbox-only (per-node confidence bands) |
| HF-038 | `graph.routing.after_extraction` (also fingerprints judge eligibility and dispatch) | With `confidence.judge_before_confidence_retry: true`, a valid first extraction reaches its judge before an untargeted confidence-only retry. A read below HF-035's archive floor keeps its existing bounded reread: a judge cannot clear that floor, so judging first would discard a chance to recover. Hard failures, transient errors, lost windows, schema/coverage failures and conflicts keep their routes. Judge and arbiter budgets stay unchanged. On by default for new runs. | sandbox-only (default judge-first confidence retry) |
| HF-039 | `agents.judge.CompletenessJudge.judge_completeness` (also fingerprints `judge_extraction_correctness`) | With `confidence.judge_class_guidance: true`, both verification methods receive class-specific source-grounding rules. The existing managed system prompt, requested schema, transport, parse-repair bounds, returned scores and routing are preserved. No extra inference call. On by default for new runs; not numeric calibration or demonstrated live improvement. | sandbox-only (default class-specific verification rubric) |
| HF-040 | `graph.routing.after_judge` (also fingerprints `after_arbiter` and `after_extraction`) | With `confidence.skip_settled_verification: true`, an extraction under its class's HF-035 archive floor whose confidence retry and arbiter repair are both spent goes to review without another judge, arbiter or boss call. From that state every verdict or ruling ends in `human_review` (a complete verdict or an acceptance meets the floor, a repair order is over its bound), so only calls that cannot change the route are removed. Retries, budgets, floors, the review cause and an owed correcting-judge ruling are unchanged. On by default for new runs. | sandbox-only (default skip of settled floor-review verification) |
| HF-041 | `agents.judge.CompletenessJudge.judge_completeness` (also wraps `judge_extraction_correctness`; fingerprints it, `_is_content_field` and `langchain_agents.specialist_agents.get_extraction_schema`) | With `confidence.judge_field_contract: true`, both verification methods receive a field contract: each requested field's definition and allowed values as the specialist's schema gave them (`schema_guide` descriptions included), narrowed and extended by HF-024's subclass choice exactly as the expected-field list is (a retained field the subclass guide re-described carries that guide text, recorded with the subclass review; a corporate subclass's extension fields, which the registry's request schema leaves undescribed, carry the Dojo registry's definition and location, in the review only), followed by `JUDGE_FIELD_CONTRACT_RULES`: audit a value against its own definition, accept any listed value the source supports unless another listed value clearly fits better (and name it), never require a value outside the list. The vendored completeness call saw names and types only, and the accuracy call no field list at all. Scores, labels, routes, models and call counts are unchanged; no extra call. On by default for new runs. | sandbox-only (the judge audits fields it was never given definitions for) |
| HF-042 | `agents.judge.CompletenessJudge.judge_completeness` (a pass-through layer; wraps the staticmethod `CompletenessJudge._field_list` outside HF-024 and fingerprints it and `langchain_agents.specialist_agents.get_extraction_schema`) | The completeness judge's expected-field list keeps only the fields the specialist's request schema asks for, plus any field HF-024's subclass review added for the document; a sandbox schema extension field (merger `agreement_date`) stays exactly when the document's `schema_extensions_requested` record (the one SHF-025 scores from) lists it, and the correcting judge's requested fields and definitions follow the same record. The vendored list is every content field of the class's Pydantic model, and the insurance model carries `cms_source_table`, which the pipeline derives from the sorter subclass (`doc_inventories.enrich_extraction`) and never asks of the specialist, so every insurance claim was judged against a field no extraction can supply. The other four classes' lists already equal their request schemas and do not change. Always on; recorded in every lock's `vendor_hotfixes`, so an older lock refuses to resume until re-locked (`tests/test_judge_requested_field_list.py`). | upstream issue to be filed (llm-mailroom: the completeness judge expects the derived `cms_source_table`) |
| HF-047 | `graph.build_graph._retry_handoff_summary` (records violations in HF-020/HF-021's corporate wrappers) | With `confidence.schema_error_detail: true` (overlay default on since 2026-12-01 with the all-toggles stack; a run may set false), a corporate reply HF-020/HF-021 reject because it breaks its composed schema keeps each violation as `field: problem` (the rule broken, never the value; at most 8) on the parse-error extraction, and the retry handoff names them (at most 800 characters) instead of only "the previous reply could not be parsed". Valid replies, routes, budgets and scores are unchanged; the rejected answer is still discarded (keeping its valid fields would skip the retry, an owner decision). | sandbox-only (a schema-rejected corporate reply is retried blind) |
| HF-048 | `agents.base.BaseAgent._configured_max_tokens` (pass-through; changes the HF-002/HF-013 re-ask; fingerprints `_call_structured` and both judge methods) | With `confidence.judge_length_reask: true` (overlay default on since 2026-12-01 with the all-toggles stack; a run may set false; a run whose judge route has no price-sheet row, such as vLLM, must set `judge_length_reask: false` itself, as `config/runs/examples/pipeline-modal.yaml` does, or a cut reply becomes a judge error), a judge reply that failed to parse because its completion reached the request's output cap (the usage noted beside HF-004) is re-asked with a larger cap: twice the cap, at most 16,384, the model's `max_completion_tokens` in `config/api_prices.yaml` and what its context window leaves beside the estimated prompt, with a note that the reply was cut off. When no larger cap fits (or the model has no price-sheet row) no identical re-ask is made: the judge error path takes the document. Other parse failures are re-asked as before. | sandbox-only (a judge reply cut at its output cap is re-asked with the same cap) |
| HF-049 | `graph.routing.after_arbiter` (pass-through; route rules on HF-040's nodes, just ahead of HF-040) | With `confidence.park_below_floor_after_reread: true` (default off), an extraction under its HF-035 archive floor whose confidence retry is spent parks without a judge, arbiter or boss call even while the arbiter repair is unspent. That gives up the partial verdict -> arbiter repair -> floor-clearing re-read path, so archives can fall; it needs an owner-approved A/B before any production spec sets it. | sandbox-only (opt-in, unmeasured) |
| HF-052 | `agents.judge.build_structured_schema` (fingerprints both judge methods) | With `confidence.judge_reasoning_first: true` (top level; overlay default on since 2026-12-01 with the all-toggles stack; a run may set false), the judge schemas embedded in its json-mode prompt list `reasoning` before the score and label, so the verdict is written after the reasoning. The vendored order (`score -> label -> reasoning`) with the judge's default `reasoning_effort: none` made the model commit its verdict first: in the rc17 smoke 15 of 27 `partial` verdicts carried reasoning that cleared the extraction. Keys, required set, parsing, labels and routes are unchanged. | sandbox-only (the judge commits its verdict before its reasoning) |
| HF-053 | `graph.routing.after_judge` (pass-through; one route rule first on `judge_verify`; fingerprints `_extraction_still_unsure` and `_unadjudicated_conflict`) | With `confidence.by_class.<class>.gate_archive_min_accept` (per class, default unset) and an `extraction_gate` block that covers the class, a `partial` judge verdict whose extraction-gate `accept_probability` is at or above the cutoff archives instead of going to the arbiter, a re-extraction or a person. An `incomplete` verdict, a judge or transient error, a missing gate answer, an unsure or conflicted extraction and one under its HF-035 floor keep the router's answer. Evidence: only `insurance_claim` has a cutoff at the 0.90 precision target (0.64, recall 0.44, n 986, good = score 0.80, `extraction-gate-luna-v1.3.0-corrected`); no other class may set it without new calibration. `extraction_gate.classes` limits the gate calls to the gated classes. | sandbox-only (llm-mailroom `decision_slots` `archive_gate` is not in the pinned vendor) |
| HF-054 | `llm.retry._is_retryable` | Always on. A provider response body that is not JSON (the OpenAI SDK's `json.JSONDecodeError` while reading it) is a transient transport failure: `retry_chat_completion` retries it like a 5xx and a node counts it against its transient budget. OpenRouter keeps a slow non-streaming request open with whitespace; when the upstream fails after that, the 200 body is only whitespace. In `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry` this parked `DOC-2aa6196b22606d9c` (score 1.0) as `judge_error` (`Expecting value: line 9 column 1 (char 44)`). A model's unparsable answer is unaffected: agents parse the returned content themselves. | sandbox-only (a truncated provider body is a transport failure) |
| HF-055 | `graph.routing.after_judge` (pass-through; one route rule on `judge_verify`, right behind HF-053 and ahead of HF-011; fingerprints `_extraction_still_unsure` and `_unadjudicated_conflict`) | With `confidence.by_class.<class>.judge_archive_min_score` (per class, default unset; the overlay sets `merger_agreement` and `insurance_claim` to 0.85 since 2026-12-01: mergers from the rb1-r13b devm30 af-base/af-mj85 pair, insurance claims by owner decision on a replay over 20 local runs on rc.18 truth, where 15 of 19 such extractions scored at least 0.90 and all at least 0.80, the rate of first-pass `complete` verdicts (96 of 122); `tests/test_judge_archive_default.py` pins both), a `partial` verdict on the first judge pass (`judge_pass_count` 1) whose `judge_score` is at or above the cutoff archives instead of going to the arbiter, a re-extraction or a person. A later pass, an `incomplete` verdict, a judge or transient error, a missing score, an unsure or conflicted extraction and one under its HF-035 floor keep the router's answer. Evidence (offline routing replay over 28 runs, 1,076 scored documents): on `insurance_claim`, a first-pass `partial` scoring 0.8 or more at extraction confidence 0.96 or more was good 14 of 18 times at the 0.90 bar and 18 of 18 at 0.80 (14 documents, 7 runs, mostly pre-rc17; misses 0.86-0.89). Below the 0.96 floor the same verdicts were good 3 of 16 times, so the floor stays. No other class has a cutoff that holds on the guard split. | sandbox-only (a judge-score archive cutoff derived from the routing replay) |
| HF-057 | `llm_dojo_scoring.schemas.sorter_guide.format_sorter_subclass_guide` (the Dojo sorter guide the vendored sorter and sorter reviewer render into their subclass catalog) | With `confidence.correspondence_content_subclass` (top level; overlay default on since 2026-12-01, with the production slices on reviewer question set 3.3.0, the set it was measured with; a run may set false), the correspondence catalog block types the content, not the carrier: a memo, letter, notice, demand, press release or meeting request sent, forwarded or pasted in an email takes that form, a form only mentioned, discussed or attached does not count, and a keyword alone never decides (the owner's taxonomy, [labeling guide](gold-labels/LABELING_GUIDE.md)). It replaces the corpus marker precedence; the keys, their order and every other class are unchanged. Paired with reviewer question set 3.3.0 for the Jev reviewer. | sandbox-only (the Dojo guide keeps the corpus convention; mailroom-dataset v10 decides the corpus rule) |
| HF-058 | `agents.sorter.SorterAgent.system_prompt` (the code-default sorter system prompt) | With `confidence.correspondence_content_subclass` (the HF-057 switch), the prompt's correspondence hard case, which tells the sorter to give the first form whose marker appears, is replaced by the content rule, so the system prompt agrees with HF-057's catalog. The vendored guard checks run first; every other line is unchanged. Off, the vendored prompt stands. `tests/test_correspondence_content_subclass.py`. | sandbox-only (pairs with HF-057) |
| HF-056 | `llm.retry.is_transient_error` | Always on. A code defect (`mailroom_sandbox.code_defects.is_defect`: a `TypeError` from a call that does not match its signature, Python functions and built-ins alike (`list.append() takes exactly one argument (2 given)`), `NameError`, `ImportError`, `NotImplementedError`, `SyntaxError`) seen by the transient-error predicate is recorded and raised as `CodeDefect`. Every LLM-calling node asks this predicate in its `except Exception` block and otherwise turns the exception into a parse error or a park, so a code bug read as a model that cannot extract. The runners never retry a defect, start no further document once one is recorded (also when a caller such as `graph.decision_points` swallows it) and fail the run naming it. Evidence: `ab-contracts-condensed-rc11-v1arm` failed all 30 documents on `_SpecialistBase.extract() got an unexpected keyword argument 'handoff_context'`; only the all-rows check caught it. Model, provider and other exceptions keep their handling. | sandbox-only (a code defect must fail loudly, never read as a model outcome) |
| HF-059 | `agents.judge.CompletenessJudge.judge_completeness` and `judge_extraction_correctness`; `graph.build_graph._clean_fields_for_judge` (pass-through that keeps what it strips) | With `confidence.judge_specialist_evidence` (top level; overlay default on since 2026-12-01, promoted from the rb1-r13b af-base/at-base dev pair; a run may set false), both verification calls receive the specialist's cited quote and section per field (`reasoning.entries`) and its self-reported confidence, as claims to check against the source: a quote missing from the visible source or not supporting its value is an error, and the confidence is never evidence. Used only when the judged extraction is the one the graph just cleaned, so no stale evidence reaches another call. No extra call; verdicts, routes and budgets are not overridden. Measured by a dev arm pair before any default. `tests/test_judge_specialist_evidence.py`. | sandbox-only (the vendored graph strips the evidence before verification) |
| HF-060 | `agents.base.BaseAgent._call_structured` (active only for `corporate_records_specialist`, `correspondence_specialist` and `insurance_claims_specialist`); HF-020's corporate validation | With `confidence.specialist_evidence` (top level; overlay default on since 2026-12-01, promoted with HF-059; a run may set false), those three specialists' request schema gains the contracts specialist's `reasoning` trace property (first, required: a summary and one entry per populated field with a verbatim quote and section) and the system prompt one instruction, so every gated class cites evidence for the judge (HF-059) and the evaluation. The trace is never scored (`eval.extraction_scope.TRACE_ONLY_KEYS`); HF-020 validates the corporate reply without it. Every other agent's call, and these three with the switch off, are unchanged. `tests/test_specialist_evidence.py`. | sandbox-only (the vendored schemas give only contracts and mergers a trace) |
| HF-061 | `graph.build_graph.judge_verify_node`; `agents.judge.CompletenessJudge.judge_completeness`, `judge_extraction_correctness` and `_field_list` | With `confidence.judge_flagged_fields` (top level; off in `config/taxonomy.overlay.yaml` since the devall pair missed the field-check gate, a run may set it true), both verification calls' schemas gain a required `flagged_fields` array (an enum of the judge's requested fields, HF-024/HF-042 scoping included) and the system prompt one line saying the list never changes the score or label. The node records the order-preserving union of the parsed replies' lists as `judge_flagged_fields` on the verdict update and on the judged attempt; unknown names are dropped, a reply that failed to parse contributes nothing, and a skipped pass, judge error or transient error records nothing. No extra call; verdicts, scores, findings and routes are the vendored node's. `field_review_max_fields` (K, default 3) is validated for the field-check size it feeds. `tests/test_judge_flagged_fields.py`. | sandbox-only (field-level review) |
| HF-062 | `graph.build_graph._decision_handoff`; also wraps `classify_node`, `retry_classify_node` and `agents.sorter.SorterAgent.classify_json` | The decision reviewer's sorter handoff carries the sorter's own reasoning (at most 600 characters, `decision_backends.SORTER_REASONING_CHARS`): the sorter call notes it, both classify nodes record it by document, and `_decision_handoff` adds `sorter_reasoning`. The vendored graph keeps the reasoning only below the high band (as `escalation_reason`) and never sends it. `decision_backends.decide` sends only the keys a question set lists in `handoff.fields`, so the 3.0.0-3.4.0 requests are unchanged; reviewer question set 3.5.0 lists it. Calibration freezes it from the sorter pass for such sets only. No extra call; routes are untouched. `tests/test_reviewer_decisions_v350.py`. | sandbox-only (the reviewer checks the sorter's answer without its reasoning) |
| HF-064 | `graph.build_graph._build_handoff_context` (a pass-through layer over HF-023's handoff wrapper; pins it, `_instantiate_specialist`, `extract_node`, `_run_chunked_extraction` and `retry_extract_node`) | Core-only extraction ([design](design/specs/2026-12-03-core-only-extraction-design.md), sections 3 and 4). With `job.core_fields: v1`, HF-023's choice sends the class schema restricted to the class core plus the confident subclass's add-on (`subclass_extraction.choose_core_schema`), and every fallback (a missing, `unknown`, `other` or unlisted subclass, or a class confidence below the `low` band or missing) the class core alone, never the full class schema. The merger `agreement_date` extension and the class's one clause track (`cuad_clauses` for a contract, `maud_clauses` for a merger agreement; never the other) is requested on every path that sends the main extraction schema (a merger group read asks only `maud_clauses`, and a gap retry only its requested targets, below); an add-on the vendored class schema lacks (a corporate indenture's `trustee`) is added as a string or list property. A class the core list does not carry keeps the class schema (`core:unlisted_class`). With `job.schema_guide` active for the class, a confident choice gives the core fields the subclass's guide text exactly as the guided non-core schema does (the curated `schema_guide` text still wins); a fallback keeps the class schema's own text, as the non-core fallback does. The set-up records the extraction fields of the schema chosen for the document (`schema_fields_requested`: the document-level scope the merged extraction is reviewed and scored on, recorded before a `fields_only` retry narrows a later call, so not always the exact schema of the last call), the list version (`core_fields: "v1"`) and the extraction class it was set up for (`schema_fields_class`, which SHF-035 compares with the row's true class) in the document's call-guard scope, cleared at every set-up and written only in a core run. HF-024's review record lists every non-core field as dropped, so the judge's expected-field list excludes them (HF-042 follows it). A `fields_only` retry restricts the core schema as it restricts any other. The paths that build their own request go through `subclass_extraction.core_restrict` (a no-op without the switch): the corporate composer (HF-020/HF-021) restricts its registry `request_schema` to the document's requested fields, keeping each field's registry or guide text exactly as a full run sends it, and its request becomes the requested record, so the record is what the specialist was sent; a reply key the full request carries but the core request left out (the subclass guidance block still names it) is dropped before validation when the full request accepts its value (both requests compared as sent, after a `fields_only` retry's restriction), so the reply is accepted or rejected as the full run would; the merger gap retry and dropped-field call (`merger_extract._retry`) ask only for their targets that are requested, with the MAUD questions unchanged. Without a record (no set-up ran) a listed class gets its class core and clause track; a class the core list does not carry keeps its whole request. With `job.subclass_field_note`, a native specialist's note follows the skill reference `_call_llm` appends (the full class field table), so a core prompt ends on the note; a full-schema run's subclass note keeps its place. Every structured reply's top-level keys are recorded before the pipeline pads or enriches them (`schema_fields_replied`, cleared at every set-up, core runs only), and the run scores report `reply_core_only_rate` from them. The layer itself calls through; the behaviour is in `subclass_extraction.record_choice`, and the layer puts HF-064 in the lock. Off, requests and scores do not change, but HF-064 is always installed and recorded in every lock's `vendor_hotfixes` (and SHF-035 with its re-pinned scoring targets in `scoring_hotfixes`), so every lock's hotfix identity changes: a lock written before refuses to resume until re-locked with `sandbox run preflight --config CONFIG --run-id RUN --force` (`tests/test_vendor_hotfixes.py::test_a_resume_refusal_names_the_hotfixes_that_changed`). | [Exios66/llm-mailroom#328](https://github.com/Exios66/llm-mailroom/issues/328) (opt-in core-only extraction) |

### HF-039 class-specific verification guidance

The [completed r3 routing audit](audits/2026-11-29-r3-routing-repair.md) separates
dev/calibration diagnostics from heldout and pool documents. All 34 eligible final
`complete` rulings have judge completeness score 1.0, including 18 extractions below
the diagnostic quality cutoff. A stricter numerical cutoff cannot separate them.
HF-039 instead supplies source-grounding guidance for each live class to both
completeness and accuracy calls, limited to the actual requested schema.

New runs inherit this setting from `config/taxonomy.overlay.yaml`:

```yaml
confidence:
  judge_class_guidance: true
```

This switch can also be set per class. It does not replace a provider/model pin,
change an extraction-confidence floor, force a verdict or calibrate a probability.
The managed prompt remains the head and the rubric remains outside source text;
existing request observation and spend accounting still see the complete request.
`tests/test_class_judge_guidance.py` checks both methods for all five classes,
explicit-disable behavior and idempotent installation. Correcting-judge mode is a
separate path and is not changed. Live acceptance and independent label review
remain open; use a new run lock, never rewrite or resume a completed lock here.

The paired acceptance test for HF-038 and HF-039 together is
`config/runs/ab-judge-patches-rc14-off.yaml` against `config/runs/ab-judge-patches-rc14-on.yaml`.
Both arms are `production-slice-0100` at 50 documents: the same rc.14 labels, models, prompts,
bars and 0.96 insurance floor, and the same draw. Only the two switches differ. Read the pair
with `sandbox run gate` on qualifying archive yield, accepted-below-target rate, `retry_benefit`
and measured spend. Each arm is a paid OpenRouter run and needs owner authorization to start.

### HF-040 settled floor reviews skip verification

On `production-slice-0100-r3` an insurance claim under the 0.96 floor could spend a floor reread,
a judge pass, an arbiter repair and a re-read, and then a second judge pass (one or two calls)
and a final arbiter ruling, although by then nothing could archive it: HF-035 parks a complete
verdict or an acceptance under the floor, and the arbiter's repair allowance is spent. HF-040
parks such a document as soon as the spent budgets settle it.

```yaml
confidence:
  skip_settled_verification: true
```

The rule answers only verification proposals (`judge_verify` and `boss_escalation` after an
extraction, `arbiter` after a judge pass), only for a class with an archive floor, only under the
floor, and only when `extraction_attempts > retry_max` and `arbiter_retry_count >=
arbiter_retry_max`. A judge pass or arbiter repair that can still order a recovering re-read keeps
its route, so the same documents reach review with the same reason; it removes calls, not
archives. It never answers a retry, a self-loop, a park or an owed HF-027 ruling. It is registered
ahead of HF-038 and HF-035 on each node; the three answer disjoint states, so the order changes no
route and keeps re-registration stable. `tests/test_settled_floor_review.py` runs the compiled
graph with the switch off and on (the second judge pass is gone: two calls on a complete verdict,
one on a partial), checks that a re-read that clears the floor and an unspent arbiter repair are
still judged, that a class without a floor is unchanged, and that refresh never removes a rule.
Historical locks stay inert (`legacy_thresholds`). Live savings are unmeasured.

### HF-047, HF-048 and HF-049: cost-audit switches

The 2026-12-01 cost audit found three paid calls that cannot do their job. Each fix is a run
`confidence` switch, recorded in the lock's confidence block. HF-047 and HF-048 are overlay defaults
since 2026-12-01 (the all-toggles promotion; a run may set them false, and the Modal pipeline example
sets `judge_length_reask: false` because a vLLM judge has no price row to size the re-ask). HF-049
stays off unless a run sets it.

```yaml
confidence:
  schema_error_detail: true            # HF-047
  judge_length_reask: true             # HF-048
  park_below_floor_after_reread: true  # HF-049: needs an owner-approved A/B first
```

- HF-047: one schema violation in a corporate reply discards the whole answer, and the vendored retry
  is told only that it "could not be parsed". The retry now names each violated field and rule.
  `tests/test_cost_hotfixes.py` checks the handoff with the switch off and on, that no value leaks,
  and that `schema_violations` is empty exactly when `validate_response` passes.
- HF-048: the judge's re-ask after a parse failure resent the same request with the same 4,096-token
  cap, so a reply cut at the cap was likely cut again. The tests check the raised cap, the
  fail-fast path when no cap fits, and that a parse failure under the cap is re-asked as before.
- HF-049: extends HF-040 to the state where the arbiter repair is still unspent. The compiled-graph
  test shows both switch states: off, a partial verdict buys an arbiter repair that clears the floor
  and archives; on, the same document parks after its re-read with no judge or arbiter call.

### HF-041 the judge sees the field contract

The vendored judge audits an extraction without the definitions the specialist extracted it under.
The completeness call lists each field's name and type (`intent: str | None`), and the accuracy call
lists no fields. So the judge audits categorical and date fields against its own reading of the
field name. It flags correct values, proposes values outside the closed vocabularies, and the
arbiter's repair re-read follows it.

Evidence from `judge-vs-gate-shadow-0050` (finished, dev/calibration documents only, each judged
attempt scored with the gate scorer; no model call, `scripts/judge_policy.py` plus a per-attempt
replay):

- Of the 12 re-reads that followed a `partial` verdict, 2 scored higher, 6 lower and 4 the same.
- `DOC-2082cea97e9eace8` (contract): the judge called `agreement_date` (the amendment's dated-as-of
  date, as labeled and as the specialist schema defines it) wrong and asked for the base agreement's
  date. The re-read complied and the score fell from 0.73 to 0.573.
- `DOC-d17434cee675cf41` (correspondence): the judge rejected `intent: press_communication` (labeled
  and listed in the intent vocabulary) and proposed `internal_information_digest`, which is not a
  label. The re-read changed the intent to `update` and the score fell from 0.80 to 0.60.
- Correspondence: 5 of 9 judged extractions missed the bar with a `complete` verdict (passes), against
  3 catches.

New runs inherit the switch from `config/taxonomy.overlay.yaml`; it can be set per class:

```yaml
confidence:
  judge_field_contract: true
```

The contract goes after the managed prompt (and after HF-039's rubric when both are on), never into
the source text. The corporate composer sends the Dojo registry's JSON schema, which has no field
descriptions, so a subclass's extension fields (an indenture's `trustee` and `guarantors`) reached the
judge as `(no definition given)`. The composer now records each extension field's registry
`description` and `where` text in the subclass review the contract reads. With
`confidence.specialist_field_definitions` on (the overlay default, HF-020/HF-021) the specialist's
request carries the same text, so the specialist and the judge read one definition; with it off,
the judge still sees it. It is roughly 2,100–3,300 characters per class. It does not change the score scale,
the verdict thresholds, any route, budget or floor, or the correcting judge (`judge: mode: correct`).
`tests/test_judge_field_contract.py` checks both methods for all five classes (every content field's
definition present, `confidence`/`reasoning` absent), the closed vocabularies, explicit-disable
behavior, an unknown class, HF-024 narrowing, every corporate subclass's extension definitions on the
LangChain and native paths, and stacking with HF-039 once each.
`tests/test_judge_repair_config.py` covers strict parsing, hashing, default activation through the
compiled graph and historical-lock isolation. `scripts/judge_policy.py` refuses to pool runs with and
without the contract unless `--allow-mixed-guidance` is passed. Whether it reduces wrong flags and
passes live is unmeasured: it needs a new run lock and a separately authorized dev/calibration run.

Format rules (2026-12-01, rc17 dev50 review diagnosis). The rules after the contract also say that
letter case and punctuation, a party's defined short name kept beside or left out of its full name,
and a listed role that fits the party under another word are not errors. In the `evoff` dev50 arm (its first 27 documents),
5 of the 22 `partial` verdicts were on extractions with gold quality of 0.9 or above. Their findings
were an all-caps title extracted in title case, `customer` or `supplier` for a party the document
calls a "content provider", and the `record_type` the subclass guide asks for. The rule text is
`JUDGE_FIELD_CONTRACT_RULES`. The run lock records it through the judge prompts.

### HF-038 judge-first confidence retries

The confidence retry and arbiter retry already have independent counters. The
`production-slice-0100-r3` traces show an arbiter-ordered extraction still runs
after an initial confidence retry; a `retries_exhausted` review is not proof that
the arbiter lost its slot. HF-038 addresses the avoidable blind reread instead.
It is a routing experiment, not a calibrated quality improvement.

New runs inherit this setting; a strict boolean override can be locked globally or per class:

```yaml
confidence:
  judge_before_confidence_retry: true
```

Only the first extraction, before any judge pass or arbiter repair, qualifies.
The judge must be enabled, able to review the extraction and have a pass left.
An extraction below its archive floor keeps HF-035's bounded reread instead:
a complete judge cannot clear that floor, and judging first would otherwise
park a document whose retry could have recovered. This applies below the low
band too; HF-038 never consumes the floor's recovery opportunity.
No archive is authorized by this rule. A complete verdict still passes through
HF-035 and the other archive guards; a partial verdict uses the existing
arbiter repair allowance. An explicit `false` selects the earlier routing for a
deliberately configured baseline; absent run overrides inherit `true`.
`tests/test_judge_first_retry.py` exercises the compiled graph and checks failed
reads, kill switches, class-specific bands and idempotent rule installation.
Scripted regression calls establish routing behavior, not live savings or quality.
Do not change an existing run lock or resume it under this changed hotfix module.
`tests/test_judge_repair_config.py` checks strict run-spec parsing, spec hashes,
default enablement through the compiled graph, both judge requests and historical
lock isolation. No production-slice YAML needs an added switch. Fresh locks freeze
the resolved defaults in `effective_confidence`; older frozen or legacy settings
are preserved, and the hotfix-code guard refuses execution on a changed module.

### HF-035 model-override precedence

The archive-floor calibration guard checks the model activation actually installs:
`agent_models` (including `--agent-model`) wins over `agent_routes`, then the engine.
A route naming the calibrated model cannot conceal an incompatible surgical override;
a compatible override is not rejected because its transport route names another model.
Spec validation and post-CLI preflight apply the same order. The floor, provider routes,
vendor fingerprints and completed experiment locks are unchanged.

### HF-030 section-locator follow-up

The [rc.13 offline failure audit](audits/2026-11-28-rc13-offline-failure-audit.md)
found valid long nominal headings discarded as citation sentences. The locator
now admits title-cased noun phrases while retaining sentence checks and rejecting
packed contents entries with a page number after the heading. Exact
`Consideration` / `Required Actions` titles and the defined terms
`Superior Company Proposal` / `Superior Company Acquisition Proposal` are
recognized; parent-proposal definitions are not aliases for company proposals.
This changes sandbox helper/rule bytes, not the bound vendor targets or HF IDs.
Completed locks remain immutable and must not be resumed under the changed code.
Focused locator and HF-030 read tests cover this repair; live acceptance is still
pending.

### HF-034 merger containment

The same saved smoke archived two merger agreements with partial judge verdicts
and caveat acceptances. The seven production slices and coverage spec now enable
`caveat_acceptance_parks` for all five live classes, including merger agreements.
This uses HF-034 unchanged: vendor bindings, reviewer cutoffs, model assignments,
the measured r3 baseline and production score-gate class membership are untouched.
Configuration regressions and the scripted caveat-route tests cover the policy;
they are not live acceptance.

### Corporate subclass composition

The corporate fixes were numbered HF-013–HF-015 at revision `0ade6fc5`;
the integrated registry uses HF-020–HF-022 because main already occupied HF-013–HF-019.
`corporate_extraction.request_schema` composes the eleven registered corporate shapes from
the selected Dojo source. Subclass entity fields, required keys, empty-only inapplicable core
fields and closed record types come from that registry. Confidence remains transport metadata.
The source schema and helper identities join the hotfix run-lock identity; source drift is
refused before a run. Existing experiment locks are not rewritten.

The connected graph selects from its observed sorter handoff, including reviewed routing
corrections. It never selects from evaluation ground truth. Isolated evaluation retains its
existing explicit subclass-source modes; its default does not inject the expected subclass.
When routing supplies no subclass, the core-only fallback remains visible rather than guessing
from filenames or document metadata. The subclass schema report uses these actual request
fields and reports labeled entities absent from runtime as mismatches.

The dedicated composer records the actual factual request fields in HF-024's document
scope. Empty-only compatibility slots are excluded from judge expectations and fixes;
registered entity fields are shown to both the judge and arbiter. A Phase 4 field-only retry
restricts the corporate request while the judge still reviews the complete merged result.
Native, LangChain single-window and chunked paths share this contract. Tests:
`test_corporate_composer_carries_fields_to_judge_and_field_retry` and
`test_corporate_fallback_replaces_previous_review_schema`.

### Confidence decisions

- **HF-008.** The adopted merge stays the weakest window. `compare_window_rules` reports that minimum, the maximum, and the length-weighted value from recorded `(confidence, character length)` windows. The routing audit's `window_rules` block reads those windows from each scored prediction and gives each rule's AUROC for separating documents that met the target from those that did not. Until a labelled chunked run reports it, the rule is not replaced.
- **HF-007.** A confidence at or above `judge_band_high` still reaches the judge unless a class turns it off:

  ```yaml
  confidence:
    by_class:
      correspondence: {judge_above_band: false, judge_band_high: 0.97}
  ```

  The key is a strict boolean, locked and hashed with the run; `false` is refused without an explicit
  `judge_band_high` (in the class block or at the top level), because the vendored 0.85 would skip nearly
  every flash extraction. Unset or `true` keeps judging above the band, so historical locks are unchanged,
  and the production slices still judge every class. Change a class only on evidence:
  `python scripts/judge_policy.py --run <run> [--run ...]` scores the attempt the judge first ruled on for
  every dev/calibration document (held-out is refused) and prints, per class, the judge's catches
  (flagged and below the 0.90 bar), disturbs (flagged but met it) and passes, a band table and a
  recommendation (`skip_above_band` with the config lines, `keep_judge`, `owner_decision` or
  `insufficient_evidence`). It never pools runs judged by different models. `above_band_quality` in the
  routing audit still reports above-band accuracy per class. `tests/test_judge_band_control.py` and
  `tests/test_judge_policy.py` cover the switch and the evidence.
- **HF-006.** Every live extraction schema registers `confidence`. Production `slice-0100` pins `corporate_records_specialist_condensed_v1`, `correspondence_specialist_condensed_v3`, and `insurance_claims_specialist_condensed_v3`; each asks for the share of fields found. Contracts and merger use the code-default schema, which includes the same field. A stated `0.0` stays `0.0` on the four LangChain specialists, and a missing value there uses the evidence share. Insurance keeps a stated `0.0`; a missing insurance confidence becomes the schema default `0.0`. The frozen `corporate_records_specialist_simplified.txt` still says confidence is unregistered. It is not the production pin, and its bytes stay frozen.

### Upstream llm-mailroom issues

- **J-1** ([#315](https://github.com/Exios66/llm-mailroom/issues/315)) `CompletenessJudge.judge_completeness` turns a structured-output parse failure into an
  `incomplete` 0.0 verdict instead of a judge error.
- **J-2** ([#316](https://github.com/Exios66/llm-mailroom/issues/316)) `IntakeAgent.intake_run` accepts a single-window `cleaned_text` with no length or content check, and
  `build_graph` replaces the document with it.
- **J-3** ([#317](https://github.com/Exios66/llm-mailroom/issues/317)) `pipeline.limits` bounds a document's output tokens but not its spend or call count:
  `record_usage` has no hook for a caller's cost ceiling, so a looping document is unbounded.
- **J-4** ([#318](https://github.com/Exios66/llm-mailroom/issues/318)) The filesystem bins are unbounded queues: `_DispatchPool.submit` queues every inbox file the
  rescan sees, and nothing slows `POST /v1/upload` or Gmail intake when `processing/` backs up. Each stage
  needs a maximum depth, with intake held (never dropped) at the limit.
- **J-5** ([#319](https://github.com/Exios66/llm-mailroom/issues/319)) `_run_chunked_extraction` windows any document longer than the specialist's budget whatever the
  provider, so a hosted API route pays one call per window. Chunking should be limited to self-hosted serving
  with a small context, and an API route should refuse an oversize document. The sorter and intake
  `sliding_windows` reads have the same gap.
- **J-6** ([#320](https://github.com/Exios66/llm-mailroom/issues/320)) The judge/arbiter lane has no shared loop budget. With the defaults (`retry_max` 2,
  `arbiter_retry_max` 2, `judge_max_passes` 3, two transient node re-runs) one unsure document can make
  five extractions, three judge passes and two arbiter calls and still park, because confidence retries
  and arbiter retries share `extraction_attempts` and interleave. A `partial` verdict on the last pass
  parks without the arbiter's ruling, and the transient node budget sits on top of the call-level retry
  ladder. Budgets should be per lane and a last-pass `partial` should reach the arbiter once.
- **J-7** ([#321](https://github.com/Exios66/llm-mailroom/issues/321)) Agent input and output budgets are not provider-aware. One `max_tokens` and
  `max_input_chars` per agent, sized for small self-hosted windows, truncate whole-document JSON on a
  long-context API route, and the judge/arbiter source excerpts are module constants. The sandbox covers
  it with context fit and source windows, not a hotfix.
- **J-8** (to file) `CompletenessJudge.judge_extraction_correctness` has J-1's defect: a structured-output
  parse failure returns `inaccurate` 0.0, which `judge_verify` reads as an `incomplete` verdict instead of a
  judge error. HF-013 covers it. Neither judge re-asks an unparseable answer upstream; HF-002 and HF-013 ask
  once more before raising.
- **J-9** (to file) `after_arbiter` parks `accept_with_caveats` whenever the extraction is still unsure,
  whatever the arbiter read. With provider-aware source windows (J-7) an arbiter that read the whole
  document should be able to accept with caveats, with lost chunks and conflicts still parking. HF-014
  covers it on context-fitted routes.
- **J-10** (to file) `ArbiterAgent.arbitrate` always offers `retry_extraction`, even when the graph can no
  longer grant one, so the model's ruling is replaced by a park under the arbiter's "ordered
  re-extraction" reason. The caller should pass the remaining budget. HF-015 covers it on
  context-fitted routes. Modal/vLLM still reports an ungrantable retry as "ordered re-extraction";
  HF-011 still parks it.

### What a hotfix change means for run locks

Every hotfix added or changed after a run was locked changes that lock's `vendor_hotfixes` identity:

- **HF-013** (`agents.judge.CompletenessJudge.judge_extraction_correctness`) applies on every route and
  profile wherever the accuracy judge runs, which is only after a `complete` completeness verdict. A run
  records it in `run.lock.json` under `vendor_hotfixes.fixes` (id, target, source sha256), and the
  module sha256 changes with it. A run locked from this checkout records the new hashes automatically.
  A lock written before the change would need `sandbox run preflight --force` to re-lock before it could
  resume; no run needs that today.
- **HF-002 and HF-013 ask a judge once more after a parse failure.** The wrapper calls the vendored
  method again with the same arguments when it returns the parse-failure answer. The re-ask is a call
  like any other: it passes the API call guard (and counts toward the per-document ceiling), the provider
  pins, usage capture and the spend caps. One run of the judge node therefore holds at most two calls per judge method, four
  in all, and preflight's `worst` envelope prices four judge calls per pass (`clean` and `judged` keep two).
  The envelope counts per node run: a transient HF-012 re-run of the node (up to two more) can re-ask
  again, and, like transport retries, is not priced; the per-document call ceiling still bounds spend.
  The vendored targets are unchanged, so their source fingerprints are unchanged, but the module sha256
  in a lock changes with this edit. Each re-ask is counted per judge (`asked`, `recovered`, `parked`) in
  the document's call-guard scope, copied onto the run item's pipeline result as `judge_reasks` (only when
  one happened, no document text) and totalled in the gate report's `judge_reasks` block
  (`gate.json` and `--json`; `gate.md` does not render it), so a first live run measures the parse-failure
  rate and how often the second answer parses. Every re-ask ends in exactly one of three ways: `recovered`
  (the second answer parsed as JSON; a valid answer of the wrong shape, such as `{}`, also counts, because the wrapper sees only the vendored method's processed result), `parked` (it did not parse either, so the judge raised `JudgeParseError`) or
  `errored` (the second call itself raised, a transport error or the guard's refusal, and the error
  propagates unchanged). The scope records `asked` before the second call is made and the other two after,
  and the gate derives `errored = asked - recovered - parked`, so `asked = recovered + parked + errored`
  and `parked` counts only re-asks that parked on a second parse failure. A re-ask outside a document scope
  (the standalone per-agent `judge` eval in `eval/agents.py`) is made but not counted; no shipped config
  runs that path.
- **HF-014** (`graph.routing.after_arbiter`, with three helper predicates bound by `also`) and **HF-015**
  (`agents.arbiter.ArbiterAgent.arbitrate`) change routes and requests only where
  `confidence.arbiter_full_source` is `true` and context fit widened the arbiter's source window, that
  is OpenRouter and other context-fitted API routes. Modal/vLLM and local routes are byte-for-byte
  unchanged. A run records both under `vendor_hotfixes.fixes` with the module sha256, and the key in
  its frozen `effective_confidence` (plus `arbiter_full_source_min_confidence` when the run sets it;
  unset, the floor is each class's `low` and HF-014 changes no route); a new run locks the new hashes
  and the keys automatically. A lock
  written before the change needs `sandbox run preflight --force` to re-lock before it could resume
  (no run needs it today); a legacy lock with no frozen `effective_confidence` drops the key on resume
  (`routing_audit.OVERLAY_RETRY_KEYS`) unless its own `confidence` block set it, which leaves both
  hotfixes inert.

- **J-11** (upstream issue to be filed) `INTAKE_SYSTEM_PROMPT` asks for the FULL repaired text in `cleaned_text` while intake's `max_tokens`
  is 2,048 on every route; a long enough messy document is likely to be cut off mid-JSON and the whole read (triage, section map) is lost.
  The clean should be optional and bounded, or removed from the model's job (the deterministic clerk already runs first).
- **J-12** (upstream issue to be filed) `validate_intake` turns a parse failure into a truthy `unknown` / 0.0 triage that `format_intake_prior`
  sends to the sorter, and `format_intake_prior` prints any `doc_subclass` the model invented (`validate_triage` only truncates it).
  A failed read should carry no triage; the subclass should be checked against the sorter's catalog for the primary class.

When llm-mailroom ships one of these and the sandbox vendors it, retire the matching hotfix in the
same vendor refresh.

### Known limits

- **The re-ask count rests on the judge methods being the only retry.** The HF-002 and HF-013
  fingerprints cover `judge_completeness` and `judge_extraction_correctness`, not
  `BaseAgent._call_structured`. If llm-mailroom ever adds its own parse retry there, a pass would make
  more calls than the four priced per pass without a stale fingerprint; re-check the envelope at the
  next vendor refresh.
- **The re-ask counts miss a document that raises, and a resumed document's second attempt.** A document the pipeline returns as failed
  becomes an error item whose `pred` keeps its `judge_reasks`, and the gate counts them (outcome `crashed`).
  A document that raises (a crash, or the call guard's refusal, which `_run_pipeline_doc` turns into an
  exception) writes no item at all: the run fails, a resume runs the document again in a fresh scope, and
  the first attempt's re-asks are not counted anywhere, although they were made and billed (the billed
  tokens are kept for the API budget, SAND-089). A resumed document is the same: the first row stays the evidence, so the re-asks of the
  second attempt are made and billed but not added, for an error item and a good one alike. The counts are
  therefore a lower bound on re-asks made.
- **A judge that fails to parse twice still parks the document.** HF-002 and HF-013 ask once more, so a
  single unparseable answer no longer parks a correct document, but two in a row still raise
  `JudgeParseError` (human review, counted by the gate as `parked`). Since phase 2 (L3) the re-ask carries a
  repair note and the start of the unparseable reply, so it is not the same request. How often a live judge
  fails to parse and recovers on the re-ask is unmeasured offline (the harness answers its own scripted
  verdicts); the first spend-gated run reads it from `judge_reasks` on the items and in the gate report.
- **HF-014 answers before any later `decision_point:*` route rule.** `graph.route_spec.decide_route`
  returns the first rule that answers, and HF-014's rule is registered right after HF-011's, ahead of the
  `decision_point:*` rules that `graph.decision_points` appends. A veto from such a rule on the
  `arbiter` node (for example a gate slot such as `arbiter_veto`) is therefore never consulted for a
  document HF-014 archives, which is only one whose extraction is under the class `low` and whose floor
  was lowered. It is latent today: the sandbox overlay configures no decision points (`decision_points`
  stays `{}`), and the pinned vendor snapshot has no `graph/decision_slots.py`, which the job spec's
  `decision_slots` block refers to. At the vendor refresh that ships it, register HF-014 after the slot
  rules or make its rule defer to them, and extend `tests/test_arbiter_floor_route_differential.py` with a
  veto registered before relying on both.

## Adding one

1. Reproduce the defect against the vendored code in a test.
2. Take the next free ID from [the numbering reservations](numbering-reservations.md) and add a `Hotfix` to
   `HOTFIXES` with the target's current source sha256
   (`hashlib.sha256(inspect.getsource(fn).encode()).hexdigest()`), an upstream reference and a
   wrapper that changes only the defect.
3. Add a row above and a CHANGELOG entry, and open the upstream issue.

A hotfix that rewrites text rather than behavior (HF-016 rewrites the served intake prompt) cannot be
fingerprinted by the target's source alone: its `install` raises `HotfixDrift` when the text it expects is gone,
and `apply_hotfixes` reports the fix `stale`, so the run fails preflight instead of running on a prompt the fix
no longer matches.

## Intake hotfixes in run provenance

`run.lock.json` records the hotfix set under `vendor_hotfixes` (every id, target and fingerprint, plus the sha256 of
`vendor_hotfixes.py`), so a lock written with HF-016 and HF-017 names them and a lock written before them carries
neither and refuses resume until `--force`. The prompt lock does **not** show HF-016: for the default
`code-default` intake prompt it stores no text and no hash, and for a local or Langfuse prompt it hashes the text
the run was given, not the text HF-016 serves after rewriting it. The served prompt differs from the locked one by
the CLEAN block and the section limit. Read the intake behavior from the hotfix set, not from `prompt` in the lock.

Every pipeline item record carries an `intake` block (`pred.intake` in `items.jsonl`), with no document text:
`gate_fired` (a prep is present, or the gate would have fired on the state's messy flag and length although the call raised and left no prep; that case is also `read_failed`), `windows`, `triage_class`, `triage_confidence`, `prior_sent` (an intake prior reached the sorter),
`clean_refused` (HF-003 or HF-016 refused a clean) and `read_failed` (the read ran and produced no triage). A cost estimate
counts the same gate: preflight's `context_plan` reports an `intake` block (`docs_gated`, `calls`, `input_usd`)
and adds the costliest gated document's read to each class's `clean`, `judged` and `worst` input cost. The term prices windows that HF-010 would refuse on an API route, so it errs high there. A gated document on an intake model with no API price leaves the class envelope unpriced (null), never $0. The window count is an estimate (the document over the window span less its 15% overlap); it ignores paragraph packing, so it is not an upper bound. HF-010 limits an API-routed intake to one window, so priced runs are unaffected; only a Modal/vLLM or self-hosted intake slides windows.

Known limits of the intake hotfixes (no code change; each is upstream behavior or a heuristic):

- A model class outside the vocabulary is clamped to `unknown` by upstream `validate_triage` at the model's own
  confidence, and a triage with a gist is still sent to the sorter as a prior (an honest `unknown` read is kept on
  purpose). HF-017 does not change that.
- `gate_fired` for a call that raised inside the node (no prep) is a heuristic: it re-applies the gate to the final
  state's `doc_text` and `intake_messy` flag, not to the text the node saw, so it can differ for a document whose text
  the node replaced.
- `clean_refused` from HF-016 is recorded only for a single-window read; a multi-window read never uses a clean and
  keeps no refusal.

## Isolated specialist runs and the subclass

The pipeline's extract node names the sorter's subclass in the specialist handoff and derives
fields from it (insurance `cms_source_table`, corporate `record_type`). An isolated specialist
run sees no subclass unless `job.specialist_subclass` names one (it needs
`job.pipeline_handoff: true`):

| Value | Subclass in the handoff | Use |
| --- | --- | --- |
| `none` (default) | none | prompt lineages written for "no subclass is given" |
| `gold` | the row's expected subclass (contracts: the CUAD family; refused for the merger specialist, whose subclass is its scored answer) | the specialist behind a correct sorter; derived fields copy the truth, so report them apart |
| `sorter` | a saved sorter pass (`job.specialist_subclass_file`, hashed by content) | the specialist behind that sorter, as the pipeline runs it |

## Queue-depth limits (backpressure)

Each pipeline bin has a maximum depth. When a stage reaches it, intake waits; nothing is dropped.

| Stage | Variable | Default | Who waits at the limit |
| --- | --- | --- | --- |
| `inbox` | `MAILROOM_MAX_QUEUE_DEPTH_INBOX` | 256 | The sandbox's in-process pipeline runs wait before writing a document into the shared inbox. `sandbox api eval` keeps at most this many uploads unfinished at once. |
| `dispatch` | `MAILROOM_MAX_QUEUE_DEPTH_DISPATCH` | 32 | The watcher's in-memory queue (HF-005): new inbox files stay in `inbox/`. |
| `processing` | `MAILROOM_MAX_QUEUE_DEPTH_PROCESSING` | 32 | The watcher (HF-005), as for `dispatch`. It gates new dispatch: a worker claims a queued file into `processing/` only when its slot frees, so the bin passes the limit only through claims left behind by crashed workers, and then nothing new is queued. |
| `review` | `MAILROOM_MAX_QUEUE_DEPTH_REVIEW` | 0 (off) | The watcher (HF-005). Only a person drains `review/`, so a limit there would stall an unattended batch; set one only where a reviewer is on hand. |

`0` turns a limit off; a value that is not a non-negative integer falls back to the default, with a warning.
An in-process pipeline run waits at most `MAILROOM_BACKPRESSURE_TIMEOUT_SECONDS` (default 600; `0` = no limit) for
room in a full inbox, so a stalled inbox cannot hold a run past `job.max_wall_seconds`, which is checked only
between documents. Past it the document raises `BackpressureTimeout` like any document error: a job run
(`sandbox run start`) records an error row for it and goes on, rerunning it on resume; a direct eval stops after
its in-flight documents, as it does on any failure.
`sandbox api eval` also retries an upload that the API's pause gate refused (HTTP 503 "paused") after the rate-limit
back-off. If its window stays full for `doc_timeout`, it stops sending and reports the rows it did not send.
