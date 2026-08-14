"""
data/health.py — Health-check JSON file loading and node consolidation.
"""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)

from settings import OUTPUTS_DIR


def get_all_health_files() -> list[Path]:
    """Return list of health_*.json files sorted by job_id descending (newest first)."""
    files = sorted(
        OUTPUTS_DIR.glob("health_*.json"),
        key=lambda f: _extract_job_id(f.name),
        reverse=True,
    )
    result: list[Path] = [f for f in files if f.name != "latest.json"]
    logger.debug("Found %d health file(s) in %s", len(result), OUTPUTS_DIR)
    return result


def _extract_job_id(filename: str) -> int:
    m = re.search(r"health_(\d+)\.json", filename)
    return int(m.group(1)) if m else 0


def load_health_json(path: str | Path) -> dict[str, Any] | None:
    """Load and return a health JSON file."""
    try:
        with open(path, errors="replace") as f:
            data: dict[str, Any] = json.load(f)
        logger.debug("Loaded health file: %s", path)
        return data
    except Exception as e:
        logger.warning("Failed to load %s: %s", path, e)
        return None


def get_latest_health() -> dict[str, Any] | None:
    """Load the most recent health check JSON."""
    latest: Path = OUTPUTS_DIR / "latest.json"
    if latest.exists():
        return load_health_json(latest)
    files: list[Path] = get_all_health_files()
    if files:
        return load_health_json(files[0])
    return None


def consolidate_nodes(health_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """
    The raw parser produces multiple entries for the same node (one per section).
    Consolidate them into a single entry per unique node name, merging all sections.
    """
    if not health_data or "nodes" not in health_data:
        return {}

    merged: dict[str, dict[str, Any]] = defaultdict(lambda: {"sections": {}, "flags": set()})
    for entry in health_data["nodes"]:
        name: str = entry.get("node", "unknown")
        for sec_name, sec_data in entry.get("sections", {}).items():
            if sec_name not in merged[name]["sections"]:
                merged[name]["sections"][sec_name] = sec_data
            else:
                existing = merged[name]["sections"][sec_name]
                if "parsed" in sec_data and "parsed" not in existing:
                    merged[name]["sections"][sec_name] = sec_data
                elif "raw" in sec_data and sec_data["raw"]:
                    existing_raw = existing.get("raw", "")
                    if not existing_raw:
                        merged[name]["sections"][sec_name] = sec_data

    # Recompute flags from actual merged data
    result: dict[str, dict[str, Any]] = {}
    total_flags: int = 0
    for name, data in merged.items():
        all_raw: str = "\n".join(
            sec.get("raw", "") for sec in data["sections"].values() if sec.get("raw")
        )
        flags: set[str] = set()

        slurmd_val: str = ""
        basic: dict[str, Any] = data["sections"].get("BASIC", {})
        parsed: dict[str, Any] = basic.get("parsed", {})
        slurmd_val = parsed.get("slurmd_active", "")
        if not slurmd_val:
            m = re.search(r'^slurmd_active=(.+)$', all_raw, re.M)
            slurmd_val = m.group(1).strip() if m else ""
        if slurmd_val and slurmd_val.lower() != "active":
            flags.add("slurmd!=active")
            flags.add("scheduler!=active")

        if re.search(r'\blink down\b', all_raw, re.IGNORECASE):
            flags.add("net_link_down")
        if re.search(r'(Xid|GPU has fallen off the bus|GPU Error)', all_raw, re.IGNORECASE):
            flags.add("gpu_error")
        if re.search(r'SMART.*(FAILED|BAD)', all_raw, re.IGNORECASE):
            flags.add("disk_smart")
        if re.search(r'offset[^0-9]*([1-9][0-9]\.)', all_raw, re.IGNORECASE):
            flags.add("ntp_offset_high")

        data["flags"] = list(flags)
        total_flags += len(flags)
        data["node"] = name
        result[name] = data
    logger.debug("Consolidated %d unique node(s), %d total flag(s)",
                  len(result), total_flags)
    return result
