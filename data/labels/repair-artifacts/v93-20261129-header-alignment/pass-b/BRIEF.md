# Pass B brief: read four correspondence fields from each email's own header

You are one independent labeling pass. Each input line is one Enron email: its `doc_id` and the
verbatim header lines now restored at the top of its document text (Date, From, To, Cc, Subject,
X-From, X-To, X-cc). The header belongs to the **top message** of the document, so it decides the
document's sender, recipient and date even when the body forwards or quotes older messages.
You never see the body. Do not guess from anything but these lines.

For every document write exactly one JSON line:

```json
{"doc_id": "DOC-…", "sender": "…" | null, "recipient": "…" | null,
 "additional_recipients": ["…", …], "communication_date": "YYYY-MM-DD" | null,
 "unsure": ["field", …], "note": "one short sentence, only when something was hard"}
```

## Rules

- **Names, not addresses.** Use the display name in `X-From` / `X-To` / `X-cc`. Strip the address
  in angle brackets, any Exchange path (`</O=ENRON/OU=NA/CN=RECIPIENTS/CN=…>`), surrounding quotes,
  a trailing `@ENRON` and a trailing ` (E-mail)`. Turn `Last, First M.` into `First M. Last`
  (`Sanders, Richard B.` → `Richard B. Sanders`; `Derrick Jr., James` → `James Derrick Jr.`).
  Keep a name's own parenthetical (`Scott Neal (ENE)`).
- **When the X- line holds only an address**, use that address as written there, minus a trailing
  `@ENRON` (`James_Pelland@Dell.com@ENRON` → `James_Pelland@Dell.com`). When the X- line is empty
  but `From`/`To` holds an address, use that address.
- **Splitting lists.** `X-To` and `X-cc` separate people with commas, but `Last, First` names
  contain a comma too. Use the `To` / `Cc` address lines (one address per person) to count the
  people and keep each `Last, First` pair together. Never split one person into two entries.
- **sender**: the one person in `X-From`. null only when there is no From and no X-From.
- **recipient**: the first person in `X-To`. null when `X-To` and `To` are both empty or missing.
- **additional_recipients**: every other `X-To` person after the first, then every `X-cc` person,
  in header order, no duplicates. `[]` when there are none.
- **communication_date**: the `Date` line's calendar date in its own stated time zone
  (`Tue, 23 Oct 2001 11:10:13 -0700 (PDT)` → `2001-10-23`). Do not convert to UTC.
- Put a field in `unsure` when the header is garbled or truncated and you are not confident.

## Examples (header lines → labels)

- `X-From: "Kenneth Parker" <kbparker@tecoenergy.com>@ENRON` → sender `Kenneth Parker`.
- `X-To: Forney, John M. </O=ENRON/OU=NA/CN=RECIPIENTS/CN=JFORNEY>, Jerry Watson <jmwatson@tecoenergy.com>`
  and `X-cc: Lisa Koebrich <llkoebrich@tecoenergy.com>` → recipient `John M. Forney`,
  additional_recipients `["Jerry Watson", "Lisa Koebrich"]`.
- `X-From: ARSystem <ARSystem@mailman.enron.com>@ENRON`, `X-To: approval.eol.gas.traders@enron.com`
  → sender `ARSystem`, recipient `approval.eol.gas.traders@enron.com`.
- `X-To: Stephen Bennett, Mike A Roberts, Vince J Kaminski, Karin Ahamer` with four `To` addresses
  → recipient `Stephen Bennett`, additional_recipients `["Mike A Roberts", "Vince J Kaminski", "Karin Ahamer"]`.

## Output

Write all lines, one per input document and in input order, to the output path you are given.
Do this with a short script or by writing the file directly. Never read any other file in that
directory or any other pass's output. Then reply with one line: the count of documents written
and the count with a non-empty `unsure`.
