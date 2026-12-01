# Correspondence content-type labeling pass (Mailroom v9.3, dev split)

You are one independent reading pass in a two-pass near-gold labeling job. Another agent reads the
same documents separately; you never see its work and it never sees yours.

## Paths

- G = data/runtime/gold/v93-20261201-ct-dev
- Read only `$G/brief.md` (this file) and `$G/batches/<your group>/`. Never open `$G/coordinator/`,
  `$G/label/`, `$G/check/` (except your own output file), other groups, other work directories, the
  repository's label files, run outputs or any earlier answers. Do not search the web.

## The one field: `communication_type`

Each document is correspondence (email, letter, memo, notice, demand, press material, meeting
invitation). Give each exactly one type from this closed list:

`email`, `letter`, `memo`, `notice`, `demand`, `attorney_demand`, `press_release`, `meeting_request`

The owner's rule (the correspondence specialist's taxonomy): **type the content, not the carrier.**

- A memo, letter, notice, demand, press release or meeting request that is sent, forwarded or pasted
  in an email takes that type. Signals: a MEMORANDUM / TO-FROM-RE header block, a letterhead with
  salutation and signature, a FOR IMMEDIATE RELEASE line, a formal notice, a calendar invitation.
- `email` only when the message is ordinary email correspondence with no other form inside it.
  Plain back-and-forth mail, short notes, replies and forwards of ordinary mail are `email`.
- A form that is merely **mentioned or attached** (the text says "attached is the press release",
  "see the demand letter", an attachment file name) does not make the message that form. Type what
  the text itself is.
- When an email quotes or forwards a chain, type the substantive content the document is mainly
  carrying. If an ordinary email only wraps a full pasted memo, letter, notice or release, take the
  wrapped form.
- `memo`: internal memorandum (TO/FROM/RE/DATE header, "MEMORANDUM").
- `letter`: a formal letter (letterhead or addressee block, salutation, signature/closing), on paper
  or pasted in an email.
- `notice`: a formal notice or announcement addressed to a group or the public: policy, schedule,
  outage, system or organizational announcements, legal notices.
- `demand`: demands payment or cure (past-due, remit, pay or else). Not a news item that reports a
  demand.
- `attorney_demand`: a demand signed by or sent on behalf of an attorney or law firm.
- `press_release`: a press release, and published news: wire articles, news items, news digests and
  newsletters (also when forwarded or pasted in an email).
- `meeting_request`: proposes, schedules or invites to a meeting or call (calendar invitations,
  "can we meet", conference-call details with a time).
- Keywords alone never decide: "demand" in a headline, "notice" in a phrase, "meeting" in passing.

If two types are genuinely defensible, give the better one and list the other in `alternatives`.
If none fits, use `null` and explain in `notes`.

## How to read

Read every document's whole `.txt` (all are under 22,000 characters). Do not skim titles only.

## Output

Write one JSON object per document, in batch order, to your output file (JSONL, UTF-8):

```json
{"doc_id": "DOC-…", "communication_type": "memo", "evidence": "MEMORANDUM\nTO: …",
 "carrier": "email", "alternatives": [], "confidence": "high", "notes": "short reason"}
```

- `evidence`: a verbatim quote (at most 300 characters) from the `.txt` that shows the type; for
  `email`, quote the part that shows it is ordinary mail.
- `carrier`: `email` when the text arrives as or inside email (headers, forward markers, email
  sign-off), else `none`.
- `confidence`: `high`, `medium` or `low`.
- `notes`: one sentence, why this type and not the obvious alternative.

Every `doc_id` in your batch appears exactly once. When done, print the count of lines written and
the distribution of types. Use your private work directory only for scratch files.
