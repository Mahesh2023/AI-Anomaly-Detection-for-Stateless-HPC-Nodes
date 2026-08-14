"""
benchmarks/_parsers.py — Shared SLURM output log parsers.

The SLURM health/benchmark shell scripts produce interleaved output from
multiple nodes using delimiters:
    <<<BEGIN_NODE>>>
    NODE=lmslurmnode001
    <<<SECTION_NAME>>>
    ...data...
    <<<END_NODE>>>

This module provides a generic parser that handles the node/section splitting
and delegates per-section parsing to caller-provided functions.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)


def parse_interleaved_log(
    raw_text: str,
    section_parsers: dict[str, Callable[[str], dict[str, Any]]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Parse a SLURM log with <<<BEGIN_NODE>>>/<<<END_NODE>>> markers.

    Args:
        raw_text: Full text output from SLURM job
        section_parsers: Optional dict of {section_name: parser_func} where
            parser_func(raw_text) -> dict of parsed data. If None, only raw
            text is captured per section.

    Returns:
        dict: {node_name: {section_name: {"raw": str, "parsed": dict}}}
    """
    if not raw_text:
        return {}

    section_parsers = section_parsers or {}
    nodes: dict[str, dict[str, Any]] = {}

    # Split by BEGIN_NODE markers
    blocks: list[str] = re.split(r'<<<BEGIN_NODE>>>', raw_text)

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        # Extract node name
        node_match = re.search(r'^NODE=(\S+)', block, re.M)
        if not node_match:
            continue
        node_name: str = node_match.group(1)

        # Remove END_NODE marker
        block = re.sub(r'<<<END_NODE>>>', '', block)

        # Split into sections
        sections: dict[str, dict[str, Any]] = {}
        section_blocks: list[str] = re.split(r'<<<(SECTION_\w+)>>>', block)

        # First block before any section marker (contains NODE= line)
        # Remaining blocks alternate: section_name, section_content
        for i in range(1, len(section_blocks), 2):
            sec_name: str = section_blocks[i]
            sec_raw: str = section_blocks[i + 1].strip() if i + 1 < len(section_blocks) else ""

            parsed: dict[str, Any] = {}
            # Try the specific parser first, then fall back to generic key=value
            if sec_name in section_parsers:
                try:
                    parsed = section_parsers[sec_name](sec_raw)
                except Exception as e:
                    logger.warning("Parser for %s on %s failed: %s", sec_name, node_name, e)

            # Also try generic key=value parsing
            if not parsed:
                parsed = _parse_key_value(sec_raw)

            # Clean section name (remove SECTION_ prefix for cleaner keys)
            clean_name: str = sec_name.replace("SECTION_", "")
            sections[clean_name] = {"raw": sec_raw, "parsed": parsed}

        nodes[node_name] = {"sections": sections, "node": node_name}
        logger.debug("Parsed node %s with %d sections", node_name, len(sections))

    return nodes


def _parse_key_value(text: str) -> dict[str, str]:
    """Parse simple KEY=VALUE lines from text."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if '=' in line and not line.startswith('#'):
            key, _, val = line.partition('=')
            key = key.strip()
            val = val.strip()
            if key and ' ' not in key:
                result[key] = val
    return result


def extract_section_raw(raw_text: str, section_name: str) -> str:
    """Extract raw text for a specific section from a node block.

    Useful when you need just one section from raw text without full parsing.
    """
    pattern: str = rf'<<<SECTION_{section_name}>>>(.*?)(?=<<<(?:SECTION_|END_NODE)>>>|$)'
    m = re.search(pattern, raw_text, re.DOTALL)
    return m.group(1).strip() if m else ""
