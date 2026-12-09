"""Specialist-core lineage: pinned copies of mailroom-dojo's core_v1 specialist prompts.

mailroom-dojo is the source of these prompts and of the core schemas; the files here are byte copies pinned by
sha256 in ``config/prompts/specialist_core_lineage.yaml``. Each one asks for exactly its class's
core fields in ``config/extraction/core_fields_v1.json``, the list ``job.core_fields: v1`` sends, on every subclass.
"""
from __future__ import annotations

import hashlib
import json
import re

import pytest
import yaml

from mailroom_sandbox import prompt_lineage
from mailroom_sandbox.paths import prompts_dir, repo_root

LINEAGE = yaml.safe_load((prompts_dir() / "specialist_core_lineage.yaml").read_text(encoding="utf-8"))
CORE = json.loads((repo_root() / "config" / "extraction" / "core_fields_v1.json").read_text(encoding="utf-8"))
VERSIONS = [(agent, row) for agent, rows in LINEAGE["agents"].items() for row in rows["versions"]]
FIELD_LINE = re.compile(r"^- `([a-z][a-z0-9_]*)`:")
BACKTICKED = re.compile(r"`([a-z][a-z0-9_]*)`")
TRACE_KEYS = {"confidence", "reasoning"}


def fields_block(text: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Fields"))
    names = []
    for line in lines[start + 1:]:
        if line.startswith("  "):  # a field's Where/Empty/Form lines
            continue
        match = FIELD_LINE.match(line)
        if not match:
            break
        names.append(match.group(1))
    return names


def test_every_core_file_is_in_the_lineage():
    listed = {row["version"] for _, row in VERSIONS}
    on_disk = {p.stem for p in prompts_dir().glob("*_specialist_core_v*.txt")}
    assert on_disk == listed


@pytest.mark.parametrize("agent,row", VERSIONS, ids=[row["version"] for _, row in VERSIONS])
def test_core_copy_matches_its_source_pin(agent, row):
    path = prompts_dir() / f"{row['version']}.txt"
    assert row["version"].startswith(f"{agent}_core_v")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == row["source"]["sha256"]
    assert row["status"] == "candidate"  # unmeasured: no paired run yet


@pytest.mark.parametrize("agent,row", VERSIONS, ids=[row["version"] for _, row in VERSIONS])
def test_core_copy_asks_for_exactly_the_sandbox_core(agent, row):
    text = (prompts_dir() / f"{row['version']}.txt").read_text(encoding="utf-8")
    entry = CORE["classes"][row["class"]]
    core = sorted(entry["core"])
    # one prompt per agent: every subclass of the class must ask for the core alone
    assert all(not sub["add"] and not sub["exclude"] for sub in entry["subclasses"].values())
    assert sorted(fields_block(text)) == core
    assert set(BACKTICKED.findall(text)) <= set(core) | TRACE_KEYS
    assert "sorter handed you" not in text
    assert "Output JSON only" in text


def test_core_prompts_are_never_a_default():
    stems = {row["version"] for _, row in VERSIONS}
    assert "frontrunner" not in str(LINEAGE["agents"])
    assert not stems & set(prompt_lineage.frontrunners().values())
