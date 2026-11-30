# Field briefs: dev-expansion contract round (open contract entity cells, dev split). Contract target fields: the nine below.

Label only the fields each document lists in its `batch.jsonl` `fields`.

## Contract fields (Dojo `ContractExtraction` v2; guide section "Contract fields")

| Field | Type | Definition | Where to look |
|---|---|---|---|
| `party_roles` | list | One `"<party>: <role>"` line per party. Role is exactly one of `licensor`, `licensee`, `supplier`, `customer`, `distributor`, `reseller`, `franchisor`, `franchisee`, `service_provider`, `client`, `sponsor`, `agent`, `principal`, `partner`, `lender`, `borrower`, `other`. Use the party's legal name as printed. | Preamble, defined terms ("the \"Distributor\""), recitals. |
| `signatories` | list | Persons who sign the contract, names as printed (no titles). | "IN WITNESS WHEREOF", "By:", "/s/", "Name:". A blank signature line is not a signatory. |
| `agreement_date` | date | The "dated as of" or signature date, `YYYY-MM-DD`. | Preamble, signature blocks. |
| `expiration_date` | date | End of the initial term when the text states it as a date; else null. Never compute it from a term length. | "Term", "expire", "until", "through". |
| `termination_notice_period` | free text | Notice needed to terminate the contract or to stop a renewal, as stated. Keep it short and include every stated kind (for convenience, non-renewal). | "terminate", "notice", "non-renewal". |
| `contract_value` | money (text) | Monetary consideration as a plain dollar figure Dojo parses ("$2,000,000"): a scale word written out, no currency code, no rate ("per month"). $0 is a stated amount. Never computed, never summed. Another currency: leave the field out with a note. | "fee", "price", "pay", "$". |
| `payment_terms` | free text | How and when the consideration is paid, as stated, in one short sentence. | "payable", "invoice", "within … days", "Net". |
| `territory` | free text | The stated territory of the grant, distribution or service ("worldwide", "the United States"). | "Territory", "throughout", "in the … region". |
| `dispute_forum` | name | Courts or arbitral seat for disputes, kept separate from governing law. A governing-law clause alone is not a forum. | "courts of", "jurisdiction", "venue", "arbitration", "AAA", "ICC". |

Conventions already in the catalog (follow them):

- `signatories` evidence is the signature line, e.g. `"By:  /s/ Robert W. Stallings"` or `"Name: John J. Lofquist"`.
- `party_roles` evidence is the preamble clause naming the party and its defined role.
- Exhibit or schedule-only contracts with blanks (`[•]`, `____`, `[***]` redactions): a blank is not a value.
- Absent reasons are short: `"not found in full read"` or `"not found by search"`, with a qualifier if useful
  (`"no territory stated; not found in full read"`).

Repair checks carried from the rc.13 to rc.16 audits (apply them to every value):

- `party_roles`: one contracting entity per party, by its supported full legal name. A defined term or
  short name of the same party is not another party. The role word must describe **that** party in
  **this** agreement; `other` only after checking that the source assigns no registered role.
- `signatories`: persons who actually sign, supported by an executed signature block (`/s/` or a filled
  signature). Typed names beneath blank signature lines are not signatures: `[]`.
- Dates: the current agreement's own dated-as-of or signature date. A cited earlier agreement, a press
  dateline or a filing date is not the agreement date. A relative term is not an expiration date;
  never compute one. A blank, redacted or OCR-ambiguous date that may be present is **held** (leave
  the field out, explain in `supplementary.notes`), not marked absent.
- `contract_value`: the agreement's stated overall consideration. Not one instalment, one price
  component, a share purchase, a support fee beside other purchases or a minimum-purchase floor. Hold a
  schedule or conditional value one scalar cannot represent.
- `termination_notice_period`: keep units, trigger, kind of notice and operators ("at least", "not less
  than", "within"). Cover each stated termination or non-renewal kind. A cure period or renewal-option
  exercise is not a termination notice.
- `payment_terms`, `territory`, `dispute_forum`: the operative agreement's own. Not a capital
  contribution, another venture's territory or an exhibit's forum.
- A table-of-contents entry is a locator, not evidence. Find and read the operative clause.
- Held versus absent: absent means the full read or search found the field is not stated. Unread,
  ambiguous, redacted or unrepresentable means leave the field out and say why in `supplementary.notes`.
