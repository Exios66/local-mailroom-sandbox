#!/usr/bin/env python3
"""Estimated review hours per run: the command-line entry point of :mod:`mailroom_sandbox.review_hours`.

Usage: review_hours.py RUN [RUN ...] [--pair BASE ARM] [--parked] [--parked-out FILE] [--json]

The readout lives in the package so an installed ``sandbox run results`` can use it without a
checkout; this script keeps the documented ``scripts/review_hours.py`` command working.
"""
from __future__ import annotations

import sys

from mailroom_sandbox.review_hours import *  # noqa: F401,F403 — the script's historical public names
from mailroom_sandbox.review_hours import main

if __name__ == "__main__":
    sys.exit(main())
