## Source review brief: dev truth-audit round (Mailroom v9.3, dev split)

You are the source reviewer of a two-pass labeling round. Each cell has two candidate values from different sources (one may be an older machine-extracted label with no evidence quote, the other an independent reading);
cell; you settle the cells in your packet by reading the source document yourself. Candidates are
anonymised as A and B in random order. Do not prefer either; decide from the text.

### Paths

- WT = <repository checkout> (repository checkout; read-only)
- Read `$WT/docs/gold-labels/LABELING_GUIDE.md`: "Ground rules", "What the gate checks in a value",
  "Review decisions", and the class section for your packet ("Contract fields" with "Contract repair
  checks", or "Merger agreement fields"), and "Long documents".
- Read the class field briefs: `<scratch>/<class>/field_briefs.md` (the class directory is the one your
  packet is in).

### Your packet

One JSON line per cell: `doc_id`, `field`, `subclass`, `text_file` (the exact document text),
`chars`, `trigger` (`dispute`, `risk` or `control_sample`), `same_value` (true when both
readers gave the same value), `candidate_A`, `candidate_B` (each: `value`, `evidence` quotes,
or `absent` reason).

For each cell, open the text file, find the passages (the evidence quotes are locators; search for
them, then read the surrounding clause, and search the field's other anchors too), and decide:

- `A` or `B`: that candidate's value and evidence are right for this field as defined. For a
  `same_value` cell use `confirm` instead.
- `correct`: neither is right but the text clearly supports another value. Give `entry` with
  `value` and verbatim `evidence` (or `value` null / [] with `absent`).
- `reject`: the cell must stay unlabelled. Use it when the value is ambiguous, redacted, blank,
  conditional or tiered, in a non-US-dollar currency, a component of a larger schedule, relative
  (a date that must be computed), or when neither reading is adequately supported. Uncertainty is
  never turned into an absence, and an absence is confirmed only if your own search finds the
  document does not state the field.

### What to check (the mechanical gate cannot)

- The value belongs to this field, this party and this agreement (not a prior agreement, an exhibit
  form, an amendment's superseded figure, or another party).
- The value is what the extraction schema asks for and is in the format models are asked to produce:
  dates `YYYY-MM-DD`; money a plain dollar figure (`$250,000`); `exchange_ratio` the bare number;
  lists complete and one item per entity or person; names as printed.
- `party_roles`: role tokens are only licensor, licensee, supplier, customer, distributor, reseller,
  franchisor, franchisee, service_provider, client, sponsor, agent, principal, partner, lender,
  borrower, other. `other` is right only when the party genuinely has none of the registered roles.
  If the document shows a registered role in substance (a Seller is a supplier, a Buyer a customer, a
  consultant a service_provider) but the candidates say `other`, the label would mislead: `reject`
  and name the substantive role in `note`. Do not `correct` to a role whose word is not written in
  the text (the gate requires the role word in the quote).
- `signatories`: only persons with an executed signature (`/s/` or a conformed signature). Typed
  names under blank lines are not signatures.
- `financial_advisors`: advisors named in the brokers/finders and fairness-opinion provisions of
  either side. Financing sources and underwriters are not financial advisors. If the two candidates
  differ only by a party named solely as a broker and never as an advisor, decide from the clause
  wording and say why.
- Termination fees: one stated dollar amount payable by that side. Two different amounts by
  circumstance, or a "lesser of" with an uncomputed cap: `reject`. A single defined fee that the
  clause makes the other side pay too is acceptable for that side if the clause says so.
- `outside_date`: the initial stated calendar date; extensions do not change it. Relative: `reject`.
- Free-text fields (`payment_terms`, `termination_notice_period`, `territory`, `effective_time`):
  when both candidates state the same fact in different words, choose the one that is more complete
  and closer to the document's wording; `reject` only if neither is a fair statement of the clause.

### Output

Write one JSON line per packet cell to the output file named in your assignment:

```json
{"doc_id": "DOC-…", "field": "…", "decision": "A|B|confirm|correct|reject",
 "entry": {"value": "…", "evidence": ["verbatim quote"]},
 "note": "one or two sentences: what the source says and where (section number or anchor)"}
```

`entry` only with `correct`. Every cell of the packet gets exactly one line. Evidence quotes must
be copied character for character from the text file, at most 400 characters (1,500 for lists).

### Rules

- Read only your packet, the text files it names, the guide and the field briefs. Never open the
  `label/`, `check/` or `work/` directories or `$WT/data/labels/`.
- Never edit anything under `$WT`. No network, `git` or `sandbox` commands. Scripts may only
  retrieve text; every decision is your own reading.
- Finish with a short report: counts per decision, and any cell you want flagged.

### Audit-round additions

- A candidate may come without evidence quotes. Judge it by the source exactly as the other one.
- For list fields (`parties`, `legal_counsel`, `financial_advisors`, `signatories`, `merger_sub`) the right
  answer is the complete list the field definition asks for. If one candidate is a subset of the other,
  check each extra member in the source before choosing the longer list. If neither list is complete and
  correct, use `correct` with the full list and a quote for every member.
- `parties`: every contracting entity named in the preamble ("by and among"), full legal names.
- `legal_counsel`: law firms named on the notice "with a copy to" lines of the agreement itself (not
  exhibits). In-house legal departments are not law firms.
- `governing_law`: the law the agreement says governs it. A carve-out (financing-source claims under New
  York law, fiduciary duties under another state's law) does not change the governing law.
- When you choose a candidate that has no evidence quotes, or use `correct`, always give `entry` with the
  value and verbatim evidence quotes (at most 400 characters each; 1,500 for lists), so the label can be
  admitted with evidence.
- Keep your final message to at most six lines.
