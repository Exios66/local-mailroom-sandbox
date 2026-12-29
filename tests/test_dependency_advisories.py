"""The committed ``uv.lock`` stays off dependency versions with known advisories.

Reads the real lockfile; nothing is installed and nothing is fetched. Raise a
floor when a newer advisory lands; never lower one to make a lock pass.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# No fixed release exists (3.13.0 is the newest), so it must not be locked at all.
UNFIXED = {"orjson": "CVE-2026-111182, CVE-2026-111186, CVE-2026-111189, CVE-2026-120506"}

# Package -> first release with every published fix.
FLOORS = {
    "httpx2": "2.18.2",
    "jupyter-server": "2.21.3",
    "langgraph-checkpoint": "4.4.1",
    "pypdf": "7.4.2",
    "python-dotenv": "1.2.5",
    "python-multipart": "0.0.36",
    "soupsieve": "4.1.6",
    "sqlalchemy": "2.1.10",
    "starlette": "1.11.2",
    "urllib3": "2.8.1",
}


def _release(version: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+)*", version):
        raise ValueError(f"not a plain release version: {version!r}")
    parts = [int(part) for part in version.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _problems(lock: dict) -> list[str]:
    found = []
    for package in lock["package"]:
        name, version = package["name"], package.get("version")
        if name in UNFIXED:
            found.append(f"{name} {version} has no fixed release ({UNFIXED[name]})")
        elif name in FLOORS and _release(version) < _release(FLOORS[name]):
            found.append(f"{name} {version} is below the fixed release {FLOORS[name]}")
    return found


def test_committed_lock_has_no_known_vulnerable_version():
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    assert set(FLOORS) <= {package["name"] for package in lock["package"]}
    assert _problems(lock) == []


def test_checker_reports_unfixed_and_outdated_packages():
    lock = {
        "package": [
            {"name": "orjson", "version": "3.13.0"},
            {"name": "pypdf", "version": "7.4.1"},
            {"name": "numpy", "version": "1.26.0"},
        ]
    }
    assert [item.split()[0] for item in _problems(lock)] == ["orjson", "pypdf"]
    for version in ("7.4.2", "7.10"):
        assert _problems({"package": [{"name": "pypdf", "version": version}]}) == []
