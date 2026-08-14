"""
data/loaders.py — JSON file loaders for non-health data.

Benchmark results, perftest, BMC inventory, IB validation, STREAM.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

from settings import OUTPUTS_DIR


def load_latest_perftest() -> dict[str, Any] | None:
    """Load the most recent perftest_*.json result."""
    files: list[Path] = sorted(OUTPUTS_DIR.glob("perftest_*.json"), reverse=True)
    files = [f for f in files if not f.name.startswith("perftest_raw_")]
    if not files:
        return None
    try:
        with open(files[0]) as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def load_latest_bmc_inventory() -> dict[str, Any] | None:
    """Load the most recent BMC inventory JSON."""
    latest: Path = OUTPUTS_DIR / "latest_bmc_inventory.json"
    if latest.exists():
        try:
            with open(latest) as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            pass
    files: list[Path] = sorted(OUTPUTS_DIR.glob("bmc_inventory_*.json"), reverse=True)
    if not files:
        return None
    try:
        with open(files[0]) as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def load_latest_ib_validation() -> dict[str, Any] | None:
    """Load the most recent IB fabric validation result."""
    latest: Path = OUTPUTS_DIR / "latest_ib_validation.json"
    if latest.exists():
        try:
            with open(latest) as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            pass
    return None


def load_latest_stream() -> dict[str, Any] | None:
    """Load the most recent STREAM benchmark JSON result."""
    latest: Path = OUTPUTS_DIR / "latest_stream.json"
    if latest.exists():
        try:
            with open(latest) as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            pass
    files: list[Path] = sorted(OUTPUTS_DIR.glob("stream_*.json"), reverse=True)
    files = [f for f in files if not f.name.startswith("stream_raw_")]
    if not files:
        return None
    try:
        with open(files[0]) as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
