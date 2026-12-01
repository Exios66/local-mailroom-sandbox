"""Per-call corporate extraction schemas derived from the selected Dojo registry."""
from __future__ import annotations

import copy
import json
import re
import hashlib
import math
from pathlib import Path
from typing import Any

from llm_dojo_scoring.schemas import corporate_record_schema as registry


def subclass_from_handoff(handoff: str | None) -> str | None:
    """Read only the graph's sorter header; never inspect the document or labels."""
    if not handoff:
        return None
    header = handoff.splitlines()[0]
    if not header.startswith('Sorter classification: '):
        return None
    match = re.search(r'(?:^|\s)doc_subclass=(\S+)', header)
    if not match:
        return None
    subclass = match.group(1).removesuffix('.').lower()
    if subclass not in registry.SUBCLASS_SCHEMAS:
        raise ValueError(f'Unknown corporate subclass: {subclass}')
    return subclass


def request_schema(subclass: str | None, transport_schema: dict[str, Any], *,
                   definitions: bool = False) -> dict[str, Any]:
    """The corporate request schema; ``definitions`` (``confidence.specialist_field_definitions``)
    describes each factual field: an applicable core field with the transport schema's text (the
    vendored one, or the schema guide's when it is on), an extension field with the registry's."""
    if subclass is not None and subclass not in registry.SUBCLASS_SCHEMAS:
        raise ValueError(f'Unknown corporate subclass: {subclass}')
    schema = registry.corporate_record_json_schema(subclass)
    if definitions:
        vendored = transport_schema.get('properties') or {}
        core = registry.CORE_FIELDS if subclass is None else registry.subclass_schema(subclass).core_applicable
        texts = {name: vendored[name].get('description') for name in core if isinstance(vendored.get(name), dict)}
        texts.update(entity_definitions(subclass))
        for name, text in texts.items():
            if text and name in schema['properties']:
                schema['properties'][name] = {**schema['properties'][name], 'description': text}
    # The registry schema carries no descriptions. With job.schema_guide on for corporate records, the
    # specialist reads the guide text the judge's field contract (HF-041, PR #510) shows for the same fields.
    from mailroom_sandbox.schema_guide import guide_description

    for name, spec in schema['properties'].items():
        text = guide_description('corporate_record', name)
        if text is not None:
            spec['description'] = text
    # LangChain may use this title as an OpenAI-compatible function name.
    schema['title'] = f"CorporateRecordExtraction_{subclass}" if subclass else "CorporateRecordExtraction"
    # Transport metadata is not part of Dojo's scored field registry.
    for key in ('confidence', 'reasoning'):
        if key in transport_schema.get('properties', {}):
            schema['properties'][key] = copy.deepcopy(transport_schema['properties'][key])
            schema['required'].append(key)
    return schema


def entity_definitions(subclass: str | None) -> dict[str, str]:
    """The Dojo registry's definition of each of ``subclass``'s extension fields, with where it lives.

    The registry's JSON schema carries no descriptions, so HF-041's field contract reads these for
    the fields the subclass adds (an indenture's ``trustee`` and ``guarantors``).
    """
    if subclass is None:
        return {}
    return {e.key: f"{e.description} Where: {e.where}." for e in registry.subclass_schema(subclass).entities}


def handoff_with_guidance(handoff: str | None, subclass: str | None) -> str | None:
    if subclass is None:
        return handoff
    return f'{handoff}\nCorporate subclass extraction rules: {registry.render_subclass_block(subclass)}'


REGISTRY_FINGERPRINTS = {
    "corporate_record_schema": "2f5a070a3d26b4bde90305d3824443e6c2ef6a55d257e30050eb84b12dd1ab39",
    "doc_classes": "6f6bea610e3850fcd824b6d2414c6e63acdc9547343ab744b06cc86c804cfc2e",
}


def registry_fingerprints() -> dict[str, str]:
    from llm_dojo_scoring.schemas import doc_classes
    return {name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in (("corporate_record_schema", registry), ("doc_classes", doc_classes))}


def registry_matches() -> bool:
    """Fail preflight if either selected Dojo schema source changes."""
    return registry_fingerprints() == REGISTRY_FINGERPRINTS


#: At most this many violations are named to a retry (HF-047), each at most this long.
SCHEMA_VIOLATION_LIMIT = 8
SCHEMA_VIOLATION_CHARS = 160


def schema_violations(value: Any, schema: dict[str, Any], *, allow_missing_confidence: bool = False,
                      limit: int = SCHEMA_VIOLATION_LIMIT) -> list[str]:
    """Where ``value`` breaks ``schema`` and how, as ``path: problem`` (empty when ``validate_response`` passes).

    The same checks as :func:`validate_response`, in the same order. A problem names the field and the
    rule it broke, never the value the model wrote (a retry must not repeat extracted values, #253).
    """
    if allow_missing_confidence and isinstance(value, dict) and value.get('confidence') is None:
        value = {k: v for k, v in value.items() if k != 'confidence'}
        schema = {**schema, 'properties': {k: v for k, v in schema.get('properties', {}).items()
                                         if k != 'confidence'},
                  'required': [k for k in schema.get('required', []) if k != 'confidence']}
    found: list[str] = []
    checks = {'null': lambda x: x is None, 'string': lambda x: isinstance(x, str),
              'array': lambda x: isinstance(x, list), 'object': lambda x: isinstance(x, dict),
              'number': lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
              'integer': lambda x: isinstance(x, int) and not isinstance(x, bool),
              'boolean': lambda x: isinstance(x, bool)}

    def note(path: str, problem: str) -> None:
        if len(found) < limit:
            found.append(f"{path or '(reply)'}: {problem}"[:SCHEMA_VIOLATION_CHARS])

    def walk(item: Any, spec: dict[str, Any], path: str) -> None:
        if 'enum' in spec and item not in spec['enum']:
            allowed = ", ".join(json.dumps(v) for v in spec['enum'][:12])
            note(path, f"not one of the allowed values ({allowed})")
            return
        types = spec.get('type')
        types = [types] if isinstance(types, str) else types
        if types and not any(t in checks and checks[t](item) for t in types):
            note(path, f"must be {' or '.join(str(t) for t in types)}")
            return
        if isinstance(item, list):
            if len(item) > spec.get('maxItems', float('inf')):
                note(path, f"more than {spec['maxItems']} items")
            if 'items' in spec:
                for index, element in enumerate(item):
                    walk(element, spec['items'], f"{path}[{index}]")
        if isinstance(item, dict):
            props = spec.get('properties', {})
            for key in spec.get('required', []):
                if key not in item:
                    note(f"{path}.{key}" if path else key, "required and missing")
            if spec.get('additionalProperties') is False:
                for key in sorted(set(item) - set(props)):
                    note(f"{path}.{key}" if path else key, "not a field of this schema")
            for key, element in item.items():
                if key in props:
                    walk(element, props[key], f"{path}.{key}" if path else key)
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            if not math.isfinite(item):
                note(path, "must be a finite number")
            elif item < spec.get('minimum', float('-inf')) or item > spec.get('maximum', float('inf')):
                note(path, f"outside {spec.get('minimum', '-inf')}..{spec.get('maximum', 'inf')}")

    walk(value, schema, "")
    return found


def validate_response(value: Any, schema: dict[str, Any], *, allow_missing_confidence: bool = False) -> bool:
    """Validate the subset of JSON Schema emitted by the corporate registry/transport."""
    if allow_missing_confidence and isinstance(value, dict) and value.get('confidence') is None:
        # HF-006 keeps LangChain's evidence-derived fallback for omitted/null confidence.
        # This exception never supplies or exempts an extraction field, or a stated zero.
        value = {k: v for k, v in value.items() if k != 'confidence'}
        schema = {**schema, 'properties': {k: v for k, v in schema.get('properties', {}).items()
                                         if k != 'confidence'},
                  'required': [k for k in schema.get('required', []) if k != 'confidence']}
    def valid(item: Any, spec: dict[str, Any]) -> bool:
        if 'enum' in spec and item not in spec['enum']:
            return False
        types = spec.get('type')
        types = [types] if isinstance(types, str) else types
        checks = {'null': lambda x: x is None, 'string': lambda x: isinstance(x, str),
                  'array': lambda x: isinstance(x, list), 'object': lambda x: isinstance(x, dict),
                  'number': lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
                  'integer': lambda x: isinstance(x, int) and not isinstance(x, bool),
                  'boolean': lambda x: isinstance(x, bool)}
        if types and not any(t in checks and checks[t](item) for t in types):
            return False
        if isinstance(item, list):
            if len(item) > spec.get('maxItems', float('inf')):
                return False
            if 'items' in spec and not all(valid(v, spec['items']) for v in item):
                return False
        if isinstance(item, dict):
            props = spec.get('properties', {})
            if any(k not in item for k in spec.get('required', [])):
                return False
            if spec.get('additionalProperties') is False and set(item) - set(props):
                return False
            if any(k in props and not valid(v, props[k]) for k, v in item.items()):
                return False
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            if not math.isfinite(item):
                return False
            if item < spec.get('minimum', float('-inf')) or item > spec.get('maximum', float('inf')):
                return False
        return True
    return valid(value, schema)
