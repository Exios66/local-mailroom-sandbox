"""Align the specialist output-schema descriptions with the gold labeling guide (opt-in).

The specialists append a JSON schema to every request, and its field descriptions are
what the model reads for a field's convention. For the fields that now carry repaired
truth (near-gold and interim labels), the vendored descriptions are looser than the
convention the labels follow (``docs/gold-labels/LABELING_GUIDE.md``): ``party_roles``
names no role vocabulary, ``recipient`` says only "who received it", ``urgency`` gives
no definitions, ``demand_amount`` does not say *of the recipient*. A run scored against
those labels then measures the description gap, not the prompt.

``job.schema_guide: true`` rewrites those descriptions in place at activation (types,
required keys and every other field stay as vendored); ``false`` (the default) restores
the vendored text, so a baseline is never changed silently. The flag is hashed into the
run lock only when set. Like ``provider_pins`` this wraps vendored state instead of
editing ``vendor/``.
"""

from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any

_log = logging.getLogger(__name__)

ROLES = ("licensor", "licensee", "supplier", "customer", "distributor", "reseller", "franchisor",
         "franchisee", "service_provider", "client", "sponsor", "agent", "principal", "partner",
         "lender", "borrower", "other")

#: Field descriptions in the labeling guide's terms, per specialist schema.
GUIDE_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "contract": {
        "party_roles": ("One '<party>: <role>' line per contracting party; role is exactly one of "
                        + ", ".join(ROLES) + " (other only when the text names no role)"),
        "signatories": ("Persons who sign the contract for a party, as named in the executed signature blocks, "
                        "every column of a side-by-side block; a witness, attester or notary is not a signatory, nor is "
                        "someone who signs only an appended guaranty, consent or acknowledgment"),
        "agreement_date": ("The 'dated as of' or signature date as YYYY-MM-DD, from the preamble, cover page or "
                           "signature blocks (the earliest stated execution date when the parties sign on "
                           "different dates); null only when no such date is printed"),
        "expiration_date": "End of the initial term as YYYY-MM-DD, only when the text states it as a date; else null",
        "termination_notice_period": ("Every stated termination right with its notice, one clause each, separated by "
                                      "semicolons: who may terminate, the trigger (convenience, uncured breach with "
                                      "its cure period, insolvency or bankruptcy, change of control, other) and the "
                                      "notice ('60 days' prior written notice', 'immediately upon written notice'), "
                                      "plus the notice to stop a renewal; as stated"),
        "dispute_forum": "Courts or arbitral seat for disputes, as stated; never the governing law",
        "contract_value": ("Monetary consideration as a plain dollar figure the scorer parses ('$2,000,000'): "
                           "a scale word written out, no currency code, no rate ('per month'); "
                           "$0 is a stated amount; never computed or summed"),
        "payment_terms": ("Every payment obligation, as stated: who pays whom, the amount or how it is computed "
                          "(fee, rate, royalty or revenue share) and when it is due; an amount set in an exhibit or "
                          "schedule is 'per Exhibit H' and a redacted amount is '[redacted]', never a reason for "
                          "null; null only when the agreement states no consideration"),
        "territory": "The stated territory of the grant, distribution or service, as stated",
        # The six runtime fields the catalog admits since the contract runtime-field round. An
        # agreement only dated as of a date is a documented effective_date absence
        # (signing_date_only), and a value predicted there is a false positive (SHF-001), so the
        # guide must not ask for the signing date.
        "document_name": ("The agreement's own title as printed ('Distribution Agreement'); never an exhibit "
                          "or filing caption or a cited earlier agreement"),
        "parties": ("Each distinct contracting party once, by its full legal name as written (its parenthetical "
                    "alias may follow); a defined short name is not another party, and officers who sign for "
                    "a party are not parties; follow the agreement's own definition of the Parties, so an entity "
                    "that signs only for a stated limited purpose (a guarantor or joinder signer) is not a party"),
        "effective_date": ("Date the agreement takes effect as YYYY-MM-DD: a defined Effective Date or a stated "
                           "effective or commencement date; null when the agreement is only dated, made or "
                           "entered into as of a date (that date is the agreement_date), or when only an event "
                           "(closing, last signature) sets it; never an expiration date"),
        "term_length": ("Duration of the agreement's initial term as stated, canonical phrase first ('five (5) "
                        "years from the Effective Date'); an end set by a date or an event is the term as stated "
                        "('until December 31, 2000', 'until the last Receivable is paid in full', 'until "
                        "terminated'); never a renewal, notice, warranty or other sub-period"),
        "renewal_terms": ("Renewal, extension or evergreen rollover of the agreement as stated, with its period "
                          "and mechanism; null when the agreement has none"),
        "governing_law": ("The governing-law sentence naming the jurisdiction whose laws govern, verbatim; never "
                          "the forum or venue, or a carve-out for one provision"),
    },
    "corporate_record": {
        "entity_name": "The corporation or entity the record is about, full legal name as written",
        "effective_date": ("Date the record takes effect as YYYY-MM-DD; when none is stated, its "
                           "adoption or filing date"),
        "signatories": ("People who sign the record (officers, directors, incorporators, grantors), as "
                        "printed in the execution block; [] when there is no execution block"),
        # The organisation state, also for an indenture: the rc.14 indenture labels name the issuer's
        # state, not the governing-law clause.
        "jurisdiction": ("State or country under whose law the entity is organised (e.g. 'Delaware'), "
                         "never a governing-law clause's state"),
        # record_type and intent are derived from the kind of record (CORPORATE_SUBCLASS_TRUTH, the
        # Hub's derivation, which the labels and the corporate specialist prompt follow). The vendored
        # text defined articles_of_incorporation as formation only, so the judge called a charter
        # amendment's articles_of_incorporation wrong: 14 of 14 corporate false-alarm parks on the
        # devall rc.18 arms (reports/park-diagnosis/devall-rc18).
        "record_type": None,  # filled from CORPORATE_SUBCLASS_TRUTH below
        "intent": None,
    },
    "correspondence": {
        # The text revision restores each document's own header above the body (cb1e8c98), so the
        # header IS the top message's: the rc.14 contact labels are its display names in first-last
        # order (LABELING_GUIDE.md, correspondence, "restored header"). The reply, forward and
        # salutation rules apply only to text without that header.
        "sender": ("Who sent the TOP message: the name on the header's From line (X-From) at the top of "
                   "the text, first name first and without the address ('Lavorato, John </O=ENRON/...>' -> "
                   "'John Lavorato'; the address only when no name is given), never a quoted message's From. "
                   "Without a header: the top message's signature, or X for an unsigned note above "
                   "'Forwarded by X'. Press or wire: the issuing company or media-contact line; null only "
                   "when no sender is named"),
        "recipient": ("The TOP message's first addressee: the first name on the header's To line (X-To), in "
                      "the same form as sender, a person, list or group as printed, never a quoted message's "
                      "To. Without a header: a salutation naming a person or defined group; a generic "
                      "salutation ('Dear Friends', 'All') is null"),
        "additional_recipients": ("The TOP message's other addressees: the remaining header To names, then "
                                  "its Cc names, in the same form as recipient; [] when it names no one else"),
        "communication_date": ("Date the TOP message was SENT as YYYY-MM-DD: the header's Date line when there "
                               "is one; never a quoted message's date, a deadline, meeting or invoice date"),
        "demand_amount": ("Exact dollars the sender demands THE RECIPIENT pay (218440.00 for '$218,440.00'); "
                          "null for an amount only reported, invoiced or owed by someone else"),
        "action_items": "At most 3 concrete actions the recipient is asked to take, with deadlines if stated; [] when none",
        "urgency": ("Never null: routine (neutral or unspecified), time-sensitive (a near deadline or dated "
                    "request), urgent (stated urgency: 'ASAP', 'immediately'), critical (legal, financial or "
                    "safety consequences stated as imminent)"),
    },
    # The merger entity fields the dev truth audit corrected (#531): incomplete party and counsel
    # lists, carve-outs taken as the governing law, and signing dates given as the Effective Date.
    # Curated text reaches every merger subclass, including `other`, which the registry guide does not.
    "merger_agreement": {
        "parties": ("Every contracting entity the preamble names, as written: Parent, each Merger Sub and the "
                    "Target, and any other entity that is a party"),
        "effective_date": ("The merger's Effective Date as YYYY-MM-DD only when the text states a calendar date "
                           "for it; never the date the agreement is dated, made or signed; null when a filing "
                           "or an Effective Time sets it"),
        # The labels hold the clause that sets the Effective Time; the vendored text asked for "the
        # Effective Time" as a defined-term reference, so 9 of 9 merger misarchives on the devall rc.18
        # arms had effective_time below 0.9 and the judge, auditing against that text, passed them.
        "effective_time": ("The clause that sets when the Merger becomes effective, as stated (for example on "
                           "filing of the Certificate of Merger with the Secretary of State, or a later time "
                           "agreed and specified in it), or a stated clock time and zone; never the bare defined "
                           "term ('the Effective Time'); distinct from execution and the Effective Date"),
        "governing_law": ("The jurisdiction whose laws govern the agreement (governing-law sentence only); never "
                          "a financing-source, entity-law or other one-provision carve-out"),
        "financial_advisors": ("Every financial advisor the agreement names, including in the brokers and "
                               "fairness-opinion provisions"),
        "legal_counsel": ("Every law firm on the agreement's notice copy-to lines, for each party; never a "
                          "financial advisor"),
    },
}

#: The kind of record each corporate subclass names, in the words the descriptions use.
_CORPORATE_KINDS = {
    "articles_of_incorporation": "certificate or articles of incorporation or formation",
    "charter_amendment": "charter amendment (certificate or articles of amendment, restated charter)",
    "bylaws": "bylaws or a bylaw amendment",
    "officer_certificate": "officer's or secretary's certificate",
    "board_resolution": "board or stockholder resolution or written consent",
    "indenture": "indenture",
    "rights_instrument": "rights instrument (stockholder rights, warrants, preferred-stock certificate, specimen stock)",
    "powers_of_attorney": "power of attorney",
    "subsidiary_list": "subsidiary list",
}


def _corporate_derived(field: str) -> str:
    """``record_type`` or ``intent``: allowed values and the record kind that sets each (Hub derivation)."""
    from mailroom_sandbox.scoring_hotfixes import CORPORATE_SUBCLASS_TRUTH

    index = 0 if field == "record_type" else 1
    by_value: dict[str, list[str]] = {}
    for subclass, kind in _CORPORATE_KINDS.items():
        by_value.setdefault(CORPORATE_SUBCLASS_TRUTH[subclass][index], []).append(kind)
    values = sorted({pair[index] for pair in CORPORATE_SUBCLASS_TRUTH.values()})
    rules = "; ".join(f"{', '.join(kinds)}: {value}" for value, kinds in by_value.items())
    return (f"Exactly one of {', '.join(values)}, set by the kind of record the document is, not by a "
            f"general reading of the value's name: {rules}; any other record: other. A charter amendment is "
            "articles_of_incorporation / entity_formation even though it does not form the entity"
            + ("." if field == "intent" else "; never an SEC form type (S-1, 10-K, 8-K)."))


GUIDE_DESCRIPTIONS["corporate_record"]["record_type"] = _corporate_derived("record_type")
GUIDE_DESCRIPTIONS["corporate_record"]["intent"] = _corporate_derived("intent")

_ORIGINAL: dict[str, dict[str, Any]] = {}
_APPLIED: frozenset[str] = frozenset()


def _schemas() -> dict[str, dict[str, Any]]:
    from langchain_agents import specialist_agents as sa

    return sa.SPECIALIST_SCHEMAS


def _props(schema: dict[str, Any]) -> dict[str, Any]:
    return schema.get("properties") or {}


#: The classes ``job.schema_guide: true`` guides: every specialist class (``job.spec`` lists the same five).
#: Insurance has no curated descriptions here, so it gets HF-024's registry guide text only; merger has
#: curated text for the five entity fields the dev truth audit corrected.
GUIDED_CLASSES = frozenset({"contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement"})


def guide_classes(setting: Any) -> frozenset[str]:
    """The classes a ``job.schema_guide`` value guides: ``true`` every class, a list those, else none."""
    if setting is True:
        return GUIDED_CLASSES
    if isinstance(setting, (list, tuple, set, frozenset)):
        return frozenset(str(c) for c in setting)
    return frozenset()


def apply_schema_guide(enabled: Any) -> int:
    """Set the guide descriptions of the classes ``enabled`` names (``guide_classes``) and restore the
    vendored ones everywhere else; returns fields changed."""
    global _APPLIED
    classes = guide_classes(enabled)
    schemas = _schemas()
    if not _ORIGINAL:
        for cls in GUIDE_DESCRIPTIONS:
            _ORIGINAL[cls] = {f: deepcopy(p) for f, p in _props(schemas[cls]).items()
                              if f in GUIDE_DESCRIPTIONS[cls]}
    changed = 0
    for cls, fields in GUIDE_DESCRIPTIONS.items():
        props = _props(schemas[cls])
        for field, text in fields.items():
            if field not in props:
                raise KeyError(f"vendored {cls} schema has no field {field!r}; refresh GUIDE_DESCRIPTIONS")
            want = text if cls in classes else _ORIGINAL[cls][field].get("description")
            if props[field].get("description") != want:
                props[field]["description"] = want
                changed += 1
    _APPLIED = classes
    return changed


def guide_description(doc_class: str, field: str) -> str | None:
    """``field``'s guide text while the guide is on for ``doc_class``, else None: for a composer that
    builds its own request schema instead of sending the vendored one (the corporate composer)."""
    return GUIDE_DESCRIPTIONS.get(doc_class, {}).get(field) if doc_class in _APPLIED else None


def schema_guide_active(doc_class: str | None = None) -> bool:
    """Whether the guide is set: for ``doc_class``, or for any class."""
    return bool(_APPLIED) if doc_class is None else doc_class in _APPLIED


def provenance() -> dict[str, Any]:
    """What an experiment record carries about the guide: the guided classes (sorted; empty when off)
    and the sha256 of the curated descriptions, so results before and after a guide change are told
    apart even on an unlocked (ad-hoc) run that writes no lock."""
    from mailroom_sandbox.scoring_hotfixes import value_sha

    return {"schema_guide": sorted(_APPLIED), "schema_guide_sha256": value_sha(GUIDE_DESCRIPTIONS)}
