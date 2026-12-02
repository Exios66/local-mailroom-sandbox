"""The archive of retired hotfixes (``config/hotfix_archive.yaml``).

A hotfix id is an identity: run locks record the ids of the fixes a run executed under
(``vendor_hotfixes.describe``, ``scoring_hotfixes.describe``). When a fix is retired its id moves
here instead of disappearing, so

- an id is never registered again (``tests/test_hotfix_archive.py``);
- a lock that recorded a retired fix resolves to what the fix was, and a resume of it is refused
  with the archive's reason rather than an unexplained "dropped" id (``describe_dropped``);
- a run spec that still sets a retired fix's switch parses and hashes as before, so old run
  records stay readable, but preflight refuses to run it (``spec_errors``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from mailroom_sandbox.paths import repo_root

ARCHIVE_FILE = "config/hotfix_archive.yaml"
_KINDS = frozenset({"pipeline", "scoring"})


@dataclass(frozen=True)
class RetiredHotfix:
    id: str
    kind: str
    retired: str
    reason: str
    targets: tuple[tuple[str, str], ...]
    spec_keys: tuple[str, ...]
    route_rules: tuple[str, ...]


@lru_cache(maxsize=1)
def retired() -> dict[str, RetiredHotfix]:
    """Every retired hotfix, by id."""
    import yaml

    data = yaml.safe_load((repo_root() / ARCHIVE_FILE).read_text(encoding="utf-8")) or {}
    out: dict[str, RetiredHotfix] = {}
    for fix_id, entry in (data.get("retired") or {}).items():
        entry = entry or {}
        kind = entry.get("kind")
        if kind not in _KINDS:
            raise ValueError(f"{ARCHIVE_FILE}: {fix_id} kind must be one of {sorted(_KINDS)}, got {kind!r}")
        prefix = "HF-" if kind == "pipeline" else "SHF-"
        if not str(fix_id).startswith(prefix):
            raise ValueError(f"{ARCHIVE_FILE}: a {kind} hotfix id starts with {prefix}, got {fix_id}")
        for key in ("retired", "reason"):
            if not entry.get(key):
                raise ValueError(f"{ARCHIVE_FILE}: {fix_id} lacks {key}")
        out[str(fix_id)] = RetiredHotfix(
            id=str(fix_id), kind=kind, retired=str(entry["retired"]), reason=" ".join(str(entry["reason"]).split()),
            targets=tuple((str(t["target"]), str(t["source_sha256"])) for t in entry.get("targets") or ()),
            spec_keys=tuple(str(k) for k in entry.get("spec_keys") or ()),
            route_rules=tuple(str(r) for r in entry.get("route_rules") or ()),
        )
    return out


def retired_ids(kind: str | None = None) -> frozenset[str]:
    return frozenset(i for i, e in retired().items() if kind is None or e.kind == kind)


def describe_dropped(ids: Iterable[str]) -> str:
    """Name the archive entry of each retired id in ``ids`` (empty when none is archived)."""
    archive = retired()
    notes = [f"{i} retired {archive[i].retired}: {archive[i].reason}" for i in sorted(ids) if i in archive]
    return "; ".join(notes)


def _confidence_sets(confidence: Mapping[str, Any] | None, key: str) -> bool:
    """Whether a run's ``confidence`` block sets ``key`` at the top level or for any class."""
    if not isinstance(confidence, Mapping):
        return False
    if confidence.get(key) is not None:
        return True
    by_class = confidence.get("by_class")
    return isinstance(by_class, Mapping) and any(
        isinstance(block, Mapping) and block.get(key) is not None for block in by_class.values())


def spec_errors(spec: Any) -> list[str]:
    """Preflight refusals for a run spec that still sets a retired hotfix's switch (on or off)."""
    errors = []
    for entry in retired().values():
        for key in entry.spec_keys:
            section, _, name = key.partition(".")
            if section == "job":
                hit = getattr(getattr(spec, "job", None), name, None) is not None
            elif section == "confidence":
                hit = _confidence_sets(getattr(spec, "confidence", None), name)
            else:
                raise ValueError(f"{ARCHIVE_FILE}: {entry.id} spec key {key!r} is not under job. or confidence.")
            if hit:
                errors.append(f"{key} is the switch of {entry.id}, retired {entry.retired} ({ARCHIVE_FILE}): "
                              f"{entry.reason} Remove the key, even when it is off, to run on current code.")
    return errors
