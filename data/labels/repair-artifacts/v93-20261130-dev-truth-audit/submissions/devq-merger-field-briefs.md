# Field briefs: dev-expansion merger round (open merger entity cells, dev split)

Label only the fields each document lists in its `batch.jsonl` `fields`. The `subclass` in the batch
is the corpus's; never change or infer it.

| Field | Type | Definition | Where to look |
|---|---|---|---|
| `document_name` | name | Agreement title as stated, e.g. "Agreement and Plan of Merger". | Cover page, first heading, preamble. |
| `parties` | list of names | All contracting entities as written (full legal names), each once. | Preamble "by and among". |
| `acquirer` | name | Parent acquiring the target, not its merger subsidiary. | Preamble ("Parent"). |
| `target` | name | Target company (the "Company"), not the parent or merger subsidiary. | Preamble. |
| `merger_sub` | list of names | Merger subsidiary or subsidiaries as written. `[]` only when the agreement has none. | Preamble ("Merger Sub", "Purchaser", "Acquisition Sub"). |
| `signatories` | list of names | Persons who actually sign for the parties: `/s/` or a filled signature in the execution block. Names typed under blank lines are not signatures. | "IN WITNESS WHEREOF", "By:", "/s/", "Name:" near the end, before exhibits. |
| `effective_date` | date | The actual merger Effective Date as a stated calendar date only. Never the execution or dated-as-of date. Most agreements define it by a future filing: then null, absent "defined by filing, no calendar date stated". | "Effective Date", "Effective Time", "Closing Date". |
| `effective_time` | free text | The stated Effective Time: the defining clause, in the agreement's words, kept short. | "Effective Time" definition, usually Section 1.x or 2.x. |
| `governing_law` | name | The governing law as named, e.g. "State of Delaware". Not the forum. | "Governing Law", "governed by". |
| `per_share_cash_amount` | money (text) | Stated cash per target common share, plain dollar figure as written ("$80.00"). Not aggregate value. Null with an absent reason when the consideration has no cash per share. | "Merger Consideration", "Per Share", "in cash", "Offer Price". |
| `exchange_ratio` | free text | Stated parent shares per target share, the number as written ("0.6710"). Null with an absent reason when no stock is exchanged. | "Exchange Ratio", "shares of Parent Common Stock". |
| `target_termination_fee` | money (text) | Stated fee payable by the target/Company, plain dollar figure ("$82,700,000"). | "Company Termination Fee", "Termination Fee" definition. |
| `parent_termination_fee` | money (text) | Stated reverse termination fee payable by Parent. Null with an absent reason when the agreement has none. | "Parent Termination Fee", "Reverse Termination Fee". |
| `outside_date` | date | The Outside Date / End Date / Termination Date as a stated calendar date (the initial one; record extensions in notes). | "Outside Date", "End Date", "Termination Date", "on or before". |
| `financial_advisors` | list of names | Financial advisors named in the brokers/finders and fairness-opinion provisions, as written. | "financial advisor", "Brokers", "fairness", "opinion of". |
| `legal_counsel` | list of names | Law firms named on notice "with a copy to" lines. | "Notices", "with a copy", "LLP". |

Conventions already in the truth set (follow them):

- Money: `$` and the digits with commas and cents as written. Write a scale word out
  ("$5 million" becomes "$5,000,000"). The quote must show the same figure with a `$`, `US$` or `USD`
  marker. Never compute, convert or pick among several conditional fees.
- Hold, do not guess: when the fee is tiered or conditional (two different amounts by circumstance),
  when the amount is not in US dollars, when an outside date is relative ("six months after"), or when
  two readings are equally supported, **leave the field out** and explain in `supplementary.notes`,
  giving the passages. An absent label (`null` / `[]` plus `absent`) is only for a field the search
  shows the agreement does not state.
- Lists: every item needs its own quote that shows it. Names as printed, no titles.
- `acquirer`, `target`, `merger_sub`: distinguish them. In a holding-company or two-step structure,
  take the roles the preamble assigns ("Parent", "Company", "Merger Sub"); if the preamble and the
  execution block name different entities, hold the field and say so.
- A table-of-contents entry is a locator, not evidence. Quote the operative clause or definition.
- These documents are 200,000 to 750,000 characters. Read the first 15,000 and last 15,000 characters,
  then Grep each field's anchors across the whole file and read around every hit. The signature page
  usually sits before the exhibits, not at the very end: search "IN WITNESS WHEREOF" and "/s/".
  Record ranges read and anchors searched in `supplementary.source_read`.
