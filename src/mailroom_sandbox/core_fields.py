"""The core-only extraction field list (design: ``docs/design/specs/2026-12-03-core-only-extraction-design.md``, section 1).

``python -m mailroom_sandbox.core_fields build`` derives ``config/extraction/core_fields_<version>.json`` from
two committed inputs: the label registry (``subclass_schemas.json``) and the choice file
(``core_fields_choice_<version>.yaml``: per class a core, per subclass an add-on, each with a reason). It refuses
a chosen field that fails an evidence rule. ``check`` rebuilds in memory and fails when the committed output no
longer matches its inputs. Both are network-free and read only committed files.

A released list is frozen (:data:`FROZEN`, ADR-0002): ``build`` never rewrites it and ``check`` compares its
committed bytes with the pinned sha256, so an edit to its choice file or the registry changes nothing. v1 and
v2 are both frozen; a correction is a new version with its own choice file.

Evidence rules (thresholds live in the choice file's ``rules:`` block, :data:`DEFAULT_RULES` is the fallback):

* ``type``: a simple type (``name``, ``date``, ``money``, ``id``, ``label``, ``entity_list:name``).
* ``descriptive``: not ``intent``, ``keywords`` or ``subject_matter``.
* ``too_little_truth``: ``valued`` (the sum of the registry's ``valued_by_set``, not ``labeled``) and its ``dev``
  part reach the class or the subclass minimum.
* ``near_constant``: the registry's dominant-value share is below ``near_constant_max``.
* ``fixed_by_subclass``: a class field's document-weighted within-subclass dominant share is below the same
  limit, taken over the subclasses that offer the field and have a ``dominant`` (the registry writes it only
  for a subclass with at least 20 values). When none has one the field is judged on its class share and marked
  ``within_subclass_unchecked``.
* ``not_scored``: the registry's effective status for the field is not ``scored``.

A class field is one every subclass carries (a subclass where the Dojo marks it ``not_applicable`` still carries
it, and is not counted as offering it). Any other field is a subclass field, keyed ``"<subclass>:<field>"``.
A subclass add may also name a class field outside the core: mailroom-dojo's family layer, a field asked
only on its family's member subclasses. It is judged on its class evidence and refused when it is already
core or the subclass field list drops it there.

A subclass ``exclude`` in the choice file names a core field left out there (mailroom-dojo's subclass
``exclude``, such as ``per_share_cash_amount`` on all-stock mergers). It must be a core field and not an add.

The output bakes in, per subclass, the core fields the existing subclass field list drops there
(``subclass_extraction_fields.json``, read only) and the choice file's excludes, so
:func:`core_field_names` needs only this list.
"""

from __future__ import annotations

import copy

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from mailroom_sandbox.paths import repo_root

SCHEMA = "mailroom.core_fields/v1"
REPO_ROOT = repo_root()
REGISTRY = REPO_ROOT / "config" / "extraction" / "subclass_schemas.json"
SUBCLASS_FIELDS = REPO_ROOT / "config" / "extraction" / "subclass_extraction_fields.json"
DEFAULT_OUT = REPO_ROOT / "config" / "extraction" / "core_fields_v1.json"
DEFAULT_CHOICE = REPO_ROOT / "config" / "extraction" / "core_fields_choice_v1.yaml"
#: The core list versions (``job.core_fields``). A released version is never edited (ADR-0002): a correction
#: is a new version beside it. v1 is frozen as #603 shipped it; v2 follows mailroom-dojo's derived schemas.
VERSIONS = ("v1", "v2")
#: The version a list names in its ``version`` key; a list without one (v1, written before the key) is v1.
DEFAULT_VERSION = "v1"
#: Released lists that never change (ADR-0002: a correction is a new version), by the sha256 of their
#: committed bytes. ``build`` never rewrites one and ``check`` compares its bytes with the pin, not with a
#: rebuild from the shared registry and field lists, which may move on after the release.
FROZEN = {"v1": "50f5d2be8f73cd1cbe1713f187c98ee4202dfe71ca26244083ac2f2b9ebbb95b",
          # Frozen 2026-12-09, before core-only step 1 runs on it, so stored v2 rows always score on these bytes.
          "v2": "85bbb3817b5ef48bbe3eb4be88a586db47e5b34702c3919aa2eff657ff7eb25b"}


def list_path(version: str) -> Path:
    """The committed core list of ``version`` (``config/extraction/core_fields_<version>.json``)."""
    if version not in VERSIONS:
        raise ValueError(f"core_fields: unknown version {version!r}; expected one of {list(VERSIONS)}")
    return REPO_ROOT / "config" / "extraction" / f"core_fields_{version}.json"


def choice_path(version: str) -> Path:
    """The choice file the ``version`` list is built from."""
    if version not in VERSIONS:
        raise ValueError(f"core_fields: unknown version {version!r}; expected one of {list(VERSIONS)}")
    return REPO_ROOT / "config" / "extraction" / f"core_fields_choice_{version}.yaml"


def list_version(lists: Mapping[str, Any]) -> str:
    """The version a parsed list names (its ``version`` key, else :data:`DEFAULT_VERSION`)."""
    return str(lists.get("version") or DEFAULT_VERSION)

DEFAULT_RULES: dict[str, Any] = {
    "types": ["name", "date", "money", "id", "label", "entity_list:name"],
    "descriptive": ["intent", "keywords", "subject_matter"],
    "class_valued_min": 30,
    "class_dev_valued_min": 10,
    "subclass_valued_min": 15,
    "subclass_dev_valued_min": 8,
    "near_constant_max": 0.90,
}
#: Subclass names the pipeline treats as a fallback; they never get an entry of their own.
FALLBACK_SUBCLASSES = frozenset({"other"})
_ROUND = 4


@dataclass(frozen=True)
class FieldEvidence:
    """What the registry says about one candidate field, in the terms the rules use."""

    field: str
    type: str | None
    scope: str  # "class" or "subclass:<key>"
    labelled: int
    valued: int
    dev_valued: int
    dominant_share: float | None
    within_subclass_share: float | None
    within_subclass_unchecked: bool
    status: str = "scored"


def _valued(entry: Mapping[str, Any]) -> tuple[int, int]:
    by_set = entry.get("valued_by_set") or {}
    return sum(int(v or 0) for v in by_set.values()), int(by_set.get("dev") or 0)


def _share(entry: Mapping[str, Any]) -> float | None:
    dominant = entry.get("dominant")
    return float(dominant["share"]) if dominant and dominant.get("share") is not None else None


def _offers(entry: Mapping[str, Any]) -> bool:
    return "not_applicable" not in (entry.get("dojo_status"), entry.get("effective_status"))


def field_evidence(registry: Mapping[str, Any], doc_class: str) -> dict[str, FieldEvidence]:
    """Evidence for every field of ``doc_class``: class fields by name, subclass fields as ``<sub>:<field>``."""
    cd = registry["classes"][doc_class]
    subs: Mapping[str, Any] = cd.get("subclasses") or {}
    out: dict[str, FieldEvidence] = {}
    names = set(cd.get("fields") or {}) | {f for sd in subs.values() for f in sd.get("fields") or {}}
    for name in sorted(names):
        entries = {k: sd["fields"][name] for k, sd in subs.items() if name in (sd.get("fields") or {})}
        if subs and len(entries) == len(subs):
            out[name] = _class_evidence(name, (cd.get("fields") or {}).get(name) or {}, entries)
        else:
            for key, entry in entries.items():
                valued, dev = _valued(entry)
                out[f"{key}:{name}"] = FieldEvidence(
                    field=name, type=entry.get("type"), scope=f"subclass:{key}",
                    labelled=int(entry.get("labeled") or 0), valued=valued, dev_valued=dev,
                    dominant_share=_share(entry), within_subclass_share=None, within_subclass_unchecked=False,
                    status=str(entry.get("effective_status") or ""))
    return out


def _class_evidence(name: str, class_entry: Mapping[str, Any], entries: Mapping[str, Mapping[str, Any]]) -> FieldEvidence:
    valued = dev = 0
    for entry in entries.values():
        v, d = _valued(entry)
        valued, dev = valued + v, dev + d
    # The class entry carries no type: it comes from the subclass entries (most common one).
    types = Counter(e["type"] for e in entries.values() if e.get("type"))
    ftype = class_entry.get("type") or (types.most_common(1)[0][0] if types else None)
    offering = [e for e in entries.values() if _offers(e)]
    weighted = [(_share(e), _valued(e)[0]) for e in offering if _share(e) is not None]
    # The mean runs over the subclasses that have a dominant share; with none, the field cannot be checked.
    total = sum(w for _, w in weighted)
    unchecked = total <= 0
    within = None if unchecked else sum(s * w for s, w in weighted) / total
    return FieldEvidence(
        field=name, type=ftype, scope="class",
        labelled=int(class_entry.get("labeled") or sum(int(e.get("labeled") or 0) for e in entries.values())),
        valued=valued, dev_valued=dev, dominant_share=_share(class_entry),
        within_subclass_share=within, within_subclass_unchecked=unchecked,
        status=str(class_entry.get("effective_status") or "scored"))


def rule_failures(ev: FieldEvidence, rules: Mapping[str, Any]) -> list[str]:
    """Codes of the rules ``ev`` fails; empty when the field may be listed."""
    codes: list[str] = []
    if ev.type not in rules["types"]:
        codes.append("type")
    if ev.field in rules["descriptive"]:
        codes.append("descriptive")
    prefix = "class" if ev.scope == "class" else "subclass"
    if ev.valued < rules[f"{prefix}_valued_min"] or ev.dev_valued < rules[f"{prefix}_dev_valued_min"]:
        codes.append("too_little_truth")
    limit = rules["near_constant_max"]
    if ev.dominant_share is not None and ev.dominant_share >= limit:
        codes.append("near_constant")
    if ev.within_subclass_share is not None and ev.within_subclass_share >= limit:
        codes.append("fixed_by_subclass")
    if ev.status != "scored":
        codes.append("not_scored")
    return codes


# ------------------------------------------------------------------ build / check


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that refuses a repeated mapping key (PyYAML would keep only the last, dropping a choice)."""

    def construct_mapping(self, node: Any, deep: bool = False) -> Any:  # type: ignore[override]
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise ValueError(f"choice file: duplicate key {key!r} at line {key_node.start_mark.line + 1}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _load_choice(choice_bytes: bytes) -> tuple[dict[str, Any], Mapping[str, Any]]:
    choice = yaml.load(choice_bytes, Loader=_UniqueKeyLoader) or {}  # noqa: S506  # nosec B506 — SafeLoader subclass
    rules = {**DEFAULT_RULES, **(choice.get("rules") or {})}
    unknown = sorted(set(rules) - set(DEFAULT_RULES))
    if unknown:
        raise ValueError(f"unknown rule keys in the choice file: {unknown}")
    return rules, choice.get("classes") or {}


def _reasoned(items: Any, where: str) -> list[tuple[str, str]]:
    if isinstance(items, Mapping):  # a single {field, reason} entry
        items = [items]
    out = []
    for item in items or []:
        if not isinstance(item, Mapping) or not item.get("field") or not item.get("reason"):
            raise ValueError(f"{where}: each entry needs a field and a one-line reason, got {item!r}")
        extra = sorted(set(item) - {"field", "reason"}, key=str)
        if extra:  # an unquoted comma in a flow-mapping reason leaves its tail behind as a stray key
            raise ValueError(f"{where}: unexpected key(s) {extra} in {item.get('field')!r}; quote a reason that holds a comma")
        out.append((str(item["field"]), str(item["reason"])))
    return out


def _entry(ev: FieldEvidence, reason: str) -> dict[str, Any]:
    def rounded(x: float | None) -> float | None:
        return None if x is None else round(x, _ROUND)

    return {"type": ev.type, "labelled": ev.labelled, "valued": ev.valued, "dev_valued": ev.dev_valued,
            "dominant_share": rounded(ev.dominant_share),
            "within_subclass_share": rounded(ev.within_subclass_share),
            "within_subclass_unchecked": ev.within_subclass_unchecked, "reason": reason}


def _checked(ev: FieldEvidence | None, rules: Mapping[str, Any], doc_class: str, label: str) -> FieldEvidence:
    if ev is None:
        raise ValueError(f"{doc_class}.{label}: not a field in the registry")
    codes = rule_failures(ev, rules)
    if codes:
        raise ValueError(f"{doc_class}.{label} fails the core-field rules: {', '.join(codes)}")
    return ev


def build(registry_path: Path = REGISTRY, choice_path: Path = DEFAULT_CHOICE, *,
          fields_path: Path = SUBCLASS_FIELDS, version: str = DEFAULT_VERSION) -> dict[str, Any]:
    """Derive the core lists; ``ValueError`` names the class, the field and the failed codes.

    ``version`` other than v1 is written as the list's ``version`` key (v1's bytes stay as committed).
    """
    registry_bytes, choice_bytes, fields_bytes = (p.read_bytes() for p in (registry_path, choice_path, fields_path))
    registry = json.loads(registry_bytes)
    drops: Mapping[str, Any] = json.loads(fields_bytes).get("classes") or {}
    rules, chosen = _load_choice(choice_bytes)
    classes: dict[str, Any] = {}
    for doc_class in sorted(chosen):
        if doc_class not in registry["classes"]:
            raise ValueError(f"{doc_class}: not a class in the registry")
        evidence = field_evidence(registry, doc_class)
        core = {}
        for name, reason in _reasoned(chosen[doc_class].get("core"), f"{doc_class}.core"):
            ev = _checked(evidence.get(name), rules, doc_class, name)
            if ev.scope != "class":
                raise ValueError(f"{doc_class}.{name}: a subclass field cannot be core; add it to a subclass")
            core[name] = _entry(ev, reason)
        adds = chosen[doc_class].get("add") or {}
        excludes = chosen[doc_class].get("exclude") or {}
        subclasses = {}
        for sub in sorted(registry["classes"][doc_class].get("subclasses") or {}):
            if sub in FALLBACK_SUBCLASSES:
                continue
            add = {}
            dropped = (drops.get(doc_class) or {}).get(sub, {}).get("drop") or []
            for name, reason in _reasoned(adds.get(sub), f"{doc_class}.add.{sub}"):
                ev = evidence.get(f"{sub}:{name}")
                if ev is None and name in evidence:  # a family field: a class field asked only on some subclasses
                    if name in core:
                        raise ValueError(f"{doc_class}.add.{sub}: {name} is already core")
                    if name in dropped:
                        raise ValueError(f"{doc_class}.add.{sub}: {name} is a field the subclass field list drops")
                    ev = _checked(evidence[name], rules, doc_class, name)
                else:
                    ev = _checked(ev, rules, doc_class, f"{sub}:{name}")
                add[name] = _entry(ev, reason)
            excluded = set(dropped) & set(core)
            for name, _reason in _reasoned(excludes.get(sub), f"{doc_class}.exclude.{sub}"):
                if name not in core:
                    raise ValueError(f"{doc_class}.exclude.{sub}: {name} is not a core field of the class")
                if name in add:
                    raise ValueError(f"{doc_class}.exclude.{sub}: {name} is also an add-on there")
                excluded.add(name)
            subclasses[sub] = {"add": add, "exclude": sorted(excluded)}
        for key, given in (("add", adds), ("exclude", excludes)):
            stray = sorted(set(given) - set(subclasses))
            if stray:
                raise ValueError(f"{doc_class}.{key}: not a listable subclass in the registry: {stray}")
        classes[doc_class] = {"core": core, "subclasses": subclasses}
    out = {"schema": SCHEMA, "registry_sha256": _sha256(registry_bytes), "choice_sha256": _sha256(choice_bytes),
           "subclass_fields_sha256": _sha256(fields_bytes), "rules": rules, "classes": classes}
    if version != DEFAULT_VERSION:
        out["version"] = version
    return out


def render(lists: Mapping[str, Any]) -> str:
    return json.dumps(lists, indent=1, sort_keys=True) + "\n"


def check(registry_path: Path = REGISTRY, choice_path: Path = DEFAULT_CHOICE, out_path: Path = DEFAULT_OUT, *,
          fields_path: Path = SUBCLASS_FIELDS, version: str = DEFAULT_VERSION) -> list[str]:
    """Problems found (empty when the committed output matches a rebuild from its inputs)."""
    if not out_path.is_file():
        return [f"{out_path.name} is missing; run `python -m mailroom_sandbox.core_fields build`"]
    try:
        expected = render(build(registry_path, choice_path, fields_path=fields_path, version=version))
    except ValueError as exc:
        return [str(exc)]
    committed = out_path.read_text(encoding="utf-8")
    if committed == expected:
        return []
    try:
        old = json.loads(committed)
    except ValueError:
        return [f"{out_path.name} is not valid JSON; rebuild it"]
    changed = [k for k in ("registry_sha256", "choice_sha256", "subclass_fields_sha256") if old.get(k) != json.loads(expected)[k]]
    what = f"an input changed ({', '.join(changed)})" if changed else "the output differs from a rebuild"
    return [f"{out_path.name} is stale: {what}; run `python -m mailroom_sandbox.core_fields build`"]


# ------------------------------------------------------------------ consumers


def read_core_fields(path: Path = DEFAULT_OUT) -> tuple[dict[str, Any], str]:
    """The parsed lists and the sha256 of the bytes they were parsed from (the value a lock records)."""
    data = path.read_bytes()
    lists = json.loads(data)
    if lists.get("schema") != SCHEMA:
        raise ValueError(f"{path.name}: expected schema {SCHEMA!r}, found {lists.get('schema')!r}")
    return lists, _sha256(data)


def core_field_names(lists: Mapping[str, Any], doc_class: str, subclass: str | None, *, confident: bool) -> frozenset[str]:
    """The fields a core-only extraction asks for.

    A fallback (``confident`` false, or a subclass the list does not carry) gets the class core alone: no
    add-on and none of the subclass excludes. A confident listed subclass gets the core plus its add-on, minus
    the core fields the existing subclass field list already drops there (``not_applicable`` and the like).
    """
    entry = lists["classes"][doc_class]
    names = set(entry["core"])
    sub = (entry["subclasses"].get(subclass) if subclass is not None else None) if confident else None
    if sub is not None:
        names -= set(sub["exclude"])
        names |= set(sub["add"])
    return frozenset(names)


def class_cores_only(lists: Mapping[str, Any]) -> dict[str, Any]:
    """``lists`` with every subclass's add-on and excludes emptied: each document is asked for its class core.

    ``job.core_subclass_schemas: false``. The subclass names stay listed, so a confident subclass keeps its
    confident path (its merger choice and guide text); only the fields it asks for change. The committed list,
    and the sha a lock records, are untouched.
    """
    out = copy.deepcopy(dict(lists))
    for entry in (out.get("classes") or {}).values():
        for sub in (entry.get("subclasses") or {}).values():
            sub["add"], sub["exclude"] = {}, []
    return out


# ------------------------------------------------------------------ CLI


def _summary(lists: Mapping[str, Any]) -> list[str]:
    lines = []
    for doc_class, entry in lists["classes"].items():
        lines.append(f"{doc_class}:")
        for name, ev in entry["core"].items():
            mark = "  [within-subclass share unchecked]" if ev["within_subclass_unchecked"] else ""
            lines.append(f"  core {name}: valued {ev['valued']} (dev {ev['dev_valued']}), "
                         f"dominant {ev['dominant_share']}, within-subclass {ev['within_subclass_share']}{mark}")
        for sub, se in entry["subclasses"].items():
            for name, ev in se["add"].items():
                lines.append(f"  add {sub}.{name}: valued {ev['valued']} (dev {ev['dev_valued']}), "
                             f"dominant {ev['dominant_share']}")
    return lines


def _check_frozen(version: str) -> list[str]:
    """A frozen list's problems: its committed bytes differ from the pinned sha256."""
    path = list_path(version)
    if not path.is_file():
        return [f"{path.name} is missing"]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest == FROZEN[version]:
        return []
    return [f"{path.name} is frozen (ADR-0002) but its bytes changed (sha256 {digest[:12]}, pinned "
            f"{FROZEN[version][:12]}); restore it and put the correction in a new version"]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mailroom_sandbox.core_fields", description=__doc__.splitlines()[0])
    parser.add_argument("--version", choices=VERSIONS, default=None,
                        help="one list version (default: every version)")
    # The subcommands take --version too, so it may come before or after them; SUPPRESS keeps
    # a subcommand from overwriting a version given before it.
    after = argparse.ArgumentParser(add_help=False)
    after.add_argument("--version", choices=VERSIONS, default=argparse.SUPPRESS,
                       help="one list version (default: every version)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build", parents=[after],
                   help="regenerate core_fields_<version>.json from the registry and its choice file")
    sub.add_parser("check", parents=[after], help="fail when a committed list is stale against its inputs")
    args = parser.parse_args(argv)
    versions = [args.version] if args.version else list(VERSIONS)
    if args.command == "build":
        if args.version in FROZEN:
            print(f"core_fields {args.version}: frozen (ADR-0002); a correction is a new version", file=sys.stderr)
            return 1
        todo = [v for v in versions if v not in FROZEN]
        if not todo:
            print("core_fields: every version is frozen (ADR-0002); add a new version to change the lists")
        for version in todo:
            try:
                lists = build(choice_path=choice_path(version), version=version)
            except ValueError as exc:
                print(f"core_fields {version}: {exc}", file=sys.stderr)
                return 1
            out = list_path(version)
            out.write_text(render(lists), encoding="utf-8")
            print("\n".join(_summary(lists)))
            print(f"wrote {out.relative_to(REPO_ROOT).as_posix()}")
        return 0
    problems = [f"{version}: {problem}" for version in versions
                for problem in (_check_frozen(version) if version in FROZEN else
                                check(choice_path=choice_path(version), out_path=list_path(version), version=version))]
    for problem in problems:
        print(f"core_fields: {problem}", file=sys.stderr)
    if not problems:
        print(f"core_fields: committed lists are current ({', '.join(versions)})")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
