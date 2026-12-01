"""Deterministic fake OpenAI client for --mock pipeline / eval runs."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock


def _content_text(content: Any) -> str:
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            else:
                parts.append(str(item))
        return "\n".join(parts)
    return str(content or "")


def _user_text(messages: list) -> str:
    if not messages:
        return ""
    last = messages[-1]
    if isinstance(last, dict):
        return _content_text(last.get("content", ""))
    return _content_text(getattr(last, "content", "") or "")


def system_text(messages: list) -> str:
    """The system messages of one call (OpenAI dicts or LangChain messages), joined.

    The agent's role is read from this and from the user message's leading instruction, never from
    the document text the user message also carries (a merger that mentions "completeness" or an
    "Arbiter" is still a specialist call).
    """
    parts = []
    for message in messages or []:
        if isinstance(message, dict):
            if message.get("role") == "system":
                parts.append(_content_text(message.get("content", "")))
        elif getattr(message, "type", None) == "system":
            parts.append(_content_text(getattr(message, "content", "") or ""))
    return "\n".join(parts)


#: How the in-graph specialist handoff begins (``graph.build_graph._build_handoff_context``).
_HANDOFF_PREFIX = "Sorter classification:"
_SPECIALIST_CUES = ("Extract this document's fields", "sorter classification above is unverified")


def _completeness_judge_call(text: str, system: str) -> bool:
    """The completeness judge, by its system prompt or the instruction its user message opens with."""
    return "quality reviewer" in system.lower() or text.lstrip().startswith("Evaluate extraction completeness")


def _extraction_arbiter_call(text: str, system: str) -> bool:
    """The extraction arbiter, by its system prompt or its user message's opening header."""
    head = text.lstrip()
    return ("You are the Arbiter" in system
            or (head.startswith("DOCUMENT TYPE:") and "\nJUDGE VERDICT:" in head.split("JUDGE FINDINGS", 1)[0]))


def oracle_extraction(fields: dict[str, Any], doc_type: str, subclass: str | None = None) -> dict[str, Any]:
    """The ground truth rewritten as a specialist would answer it.

    The ground truth stores CUAD/MAUD labels as span objects and list fields as
    JSON strings, while the scorers read the model's ``cuad_clauses`` /
    ``maud_clauses`` entries and the live schemas want lists. Echoing the raw
    labels scored contracts and mergers 0 by construction. This answer scores
    1.0 on every scoreable corpus row, so a mock run drops below 1.0 only when
    the ground truth stops reaching the scorer.
    """
    from llm_dojo_scoring.sandbox_scoring import FIELD_CATEGORY, gt_categories, gt_labels

    from mailroom_sandbox.eval.schema_adherence import schema_keys_for

    pred = dict(fields)
    cuad = gt_categories(pred.pop("cuad_clause_labels", None))
    if cuad:
        pred["cuad_clauses"] = [f"{cat}: {spans[0]}" for cat, spans in cuad.items() if spans]
        for field, cat in FIELD_CATEGORY.items():
            if cuad.get(cat) and pred.get(field) in (None, "", []):
                pred[field] = cuad[cat] if field == "parties" else cuad[cat][0]
    maud = gt_labels(pred.pop("maud_clause_labels", None))
    if maud:
        pred["maud_clauses"] = [f"{question}: {answer}" for question, answer in maud.items()]
    keys = schema_keys_for(doc_type, subclass)
    if keys:
        pred = {k: v for k, v in pred.items() if k in keys}
    for key, value in pred.items():
        if isinstance(value, str) and value.strip().startswith("["):
            try:
                decoded = json.loads(value)
            except ValueError:
                continue
            if isinstance(decoded, list):
                pred[key] = decoded
    try:
        from schemas.documents import get_extraction_schema

        model = get_extraction_schema(doc_type)
    except Exception:  # noqa: BLE001 — no live schema: keep the decoded payload
        model = None
    for name, field in (getattr(model, "model_fields", None) or {}).items():
        if pred.get(name) == "" and "list" in str(field.annotation).lower():
            pred[name] = []
    return pred


def _answer_block(text: str, header: str) -> dict[str, Any]:
    """The JSON object on the line after ``header`` in the classification arbiter's prompt."""
    _, found, rest = text.partition(f"{header}\n")
    if not found:
        return {}
    try:
        parsed = json.loads(rest.split("\n", 1)[0])
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _classification_arbiter_answer(text: str, expect: dict[str, Any], doc_type: str, conf: Any) -> dict[str, Any]:
    """A decision from the classification arbiter's own set (``agents.arbiter.CLASSIFICATION_DECISIONS``).

    The answer that names the expected class is accepted, the sorter's first; when neither does, the
    document goes to a person. ``expect["classification_arbiter_decision"]`` forces a decision.
    """
    decision = expect.get("classification_arbiter_decision")
    if not decision:
        if _answer_block(text, "SORTER ANSWER").get("doc_type") == doc_type:
            decision = "accept_sorter"
        elif _answer_block(text, "REVIEWER ANSWER").get("doc_type") == doc_type:
            decision = "accept_reviewer"
        else:
            decision = "human_review"
    return {"decision": decision, "confidence": conf, "reasoning": "mock"}


def _completeness_answer(expect: dict[str, Any]) -> dict[str, Any]:
    return {
        "completeness": expect.get("expected_score") or 0.98,
        "completeness_label": expect.get("judge_verdict") or expect.get("expected_verdict") or "complete",
        "reasoning": "mock",
    }


def _arbiter_answer(expect: dict[str, Any]) -> dict[str, Any]:
    return {
        "decision": expect.get("arbiter_decision") or expect.get("expected_decision") or "accept_with_caveats",
        "fields_to_fix": [],
        "reasoning": "mock",
        "handoff_summary": "",
    }


def _classification_arbiter_call(text: str, system: str) -> bool:
    """The classification arbiter, by its system prompt or its user message's opening header."""
    head = text.lstrip()
    return ("classification Arbiter" in system
            or (head.startswith("ALLOWED CLASSES:") and "\nSORTER ANSWER\n" in head.split("SOURCE DOCUMENT", 1)[0]))


def fake_structured_payload(user_content: str, expect: dict[str, Any], system: str | None = None) -> dict[str, Any]:
    """The mock answer to one structured call, in the calling agent's own schema.

    ``system`` is the call's system prompt. The role comes from it or from the instruction the user
    message opens with; markers that a document can contain are only consulted after those.
    """
    system = system or ""
    doc_type = expect.get("doc_type") or expect.get("expected_doc_class") or "contract"
    conf = expect.get("conf")
    if conf is None:
        # Above every class's "high" threshold (0.98 for contracts, mergers, claims),
        # so a mock document runs the whole graph instead of stopping for review.
        conf = 0.40 if expect.get("id") == "ambiguous_01" else 0.99
    fields = expect.get("expected_fields") or {}
    text = user_content or ""
    if text.startswith("Rule on this extraction."):  # the phase 4 correcting judge (its prompt quotes the document)
        return {"ruling": expect.get("judge_ruling") or "accept", "score": 0.98, "reason": "mock",
                "wrong_fields": [], "retry_fields": [], "fixes": []}
    if _completeness_judge_call(text, system):
        return _completeness_answer(expect)
    if text.lstrip().startswith(_HANDOFF_PREFIX) and any(cue in text for cue in _SPECIALIST_CUES) \
            and "Extract structured data from this corporate record:" not in text:
        # The in-graph specialist: its handoff is the instruction the user message opens with, so the
        # document it quotes cannot turn it into a judge, arbiter or sorter call.
        return {"confidence": conf, **oracle_extraction(fields, doc_type, expect.get("expected_subclass"))}
    if _extraction_arbiter_call(text, system):
        return _arbiter_answer(expect)
    if ("Classify this legal document" in text or "RE-EVALUATION REQUESTED" in text
            or "CLASSIFY THIS DOCUMENT" in text):  # the last is the sorter reviewer's prompt
        return {
            "doc_type": doc_type,
            "contract_subtype": "other" if doc_type == "contract" else None,
            # Without a subclass the sorter guardrail sends every document to review.
            "doc_subclass": expect.get("expected_subclass"),
            "confidence": conf,
            "reasoning": "mock",
        }
    if "You are the Boss" in system or text.lstrip().startswith("ADJUDICATION REQUEST"):
        return {
            "decision": expect.get("boss_decision") or expect.get("expected_decision") or "approved",
            "reasoning": "mock",
            "resolution_notes": "",
        }
    if text.startswith("Audit the factual accuracy"):  # CompletenessJudge.judge_extraction_correctness
        score = expect.get("correctness_score")
        return {
            "extraction_correctness": 0.98 if score is None else score,
            "extraction_correctness_label": expect.get("correctness_label") or "accurate",
            "reasoning": "mock",
        }
    if _classification_arbiter_call(text, system):  # decision review parked
        return _classification_arbiter_answer(text, expect, doc_type, conf)
    if "matter-record summary" in text or "compile this into" in text.lower():
        return {"summary": "mock report", "confidence": 0.9}
    if "Extract structured data from this corporate record:" in text and "JSON schema:\n" in text:
        # Native corporate requests carry the selected runtime schema in the
        # prompt. Follow that schema, including after a human changes class.
        from mailroom_sandbox.corporate_extraction import validate_response

        schema = json.JSONDecoder().raw_decode(text.split("JSON schema:\n", 1)[1])[0]
        title = schema.get("title", "")
        prefix = "CorporateRecordExtraction_"
        subclass = title[len(prefix):] if title.startswith(prefix) else None
        fields = oracle_extraction(fields, "corporate_record", subclass)
        payload = {}
        for key, spec in schema["properties"].items():
            default = [] if spec.get("type") == "array" else None
            value = conf if key == "confidence" else fields.get(key, default)
            payload[key] = value if validate_response(value, spec) else default
        return payload
    # The vendored handoff ends "Extract this document's fields accordingly...". HF-028
    # replaces that sentence with a check ("the sorter classification above is unverified").
    # Both are the in-graph specialist. Missing the rewritten cue used to fall through to
    # the raw-label payload below, which copies expected_fields, gold-only keys included.
    if ("Extract this document's fields" in text
            or "sorter classification above is unverified" in text):
        return {"confidence": conf, **oracle_extraction(fields, doc_type, expect.get("expected_subclass"))}
    payload = {"confidence": conf, "mock_extraction": True}
    payload.update(fields)
    return payload


def fake_client(expect: dict[str, Any]) -> MagicMock:
    def create(**kwargs: Any) -> MagicMock:
        messages = kwargs.get("messages") or []
        content = json.dumps(fake_structured_payload(_user_text(messages), expect, system_text(messages)))
        resp = MagicMock()
        resp.choices = [MagicMock()]
        resp.choices[0].message.content = content
        resp.usage = SimpleNamespace(prompt_tokens=12, completion_tokens=24)
        return resp

    client = MagicMock()
    client.chat.completions.create.side_effect = create
    return client
