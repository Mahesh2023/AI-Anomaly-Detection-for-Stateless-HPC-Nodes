"""
data/nvidia_history.py — Load and group historical NVIDIA benchmark results.

Scans OUTPUTS_DIR for ``nvidia_*.json`` files, groups them by benchmark
type, and returns the most recent N results per type.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Canonical benchmark type prefixes (file name → display key)
_PREFIX_MAP = {
    "nvidia_hpl": "hpl",
    "nvidia_stream": "stream",
    "nvidia_hpcg": "hpcg",
    "nvidia_hplmxp": "hplmxp",
    "nvidia_hpl_mxp": "hplmxp",
    "nvidia_osu": "osu",
    "nvidia_nccl": "nccl",
}


def _classify(filename: str) -> str | None:
    """Return the benchmark key for a given filename, or None."""
    stem = Path(filename).stem.lower()
    # Match longest prefix first to disambiguate nvidia_hpl vs nvidia_hpl_mxp
    for prefix in sorted(_PREFIX_MAP, key=len, reverse=True):
        if stem.startswith(prefix):
            return _PREFIX_MAP[prefix]
    return None


def _load_json_safe(path: Path) -> dict | None:
    """Load a JSON file, returning None on any error."""
    try:
        with open(path) as f:
            return json.load(f)
    except Exception as exc:
        logger.debug("Skipping %s: %s", path, exc)
        return None


def get_benchmark_history(outputs_dir=None, max_per_type: int = 5) -> dict:
    """Return the last *max_per_type* results for each NVIDIA benchmark.

    Parameters
    ----------
    outputs_dir : str | Path | None
        Directory to scan.  Defaults to ``settings.OUTPUTS_DIR``.
    max_per_type : int
        Maximum results to keep per benchmark type.

    Returns
    -------
    dict
        ``{"hpl": [newest, …, oldest], "stream": [...], ...}``
        Each entry is a dict loaded from the JSON file, augmented with
        ``_filename`` and ``_mtime`` keys for display/debugging.
    """
    if outputs_dir is None:
        from settings import OUTPUTS_DIR
        outputs_dir = OUTPUTS_DIR
    else:
        outputs_dir = Path(outputs_dir)

    if not outputs_dir.is_dir():
        logger.debug("Outputs dir does not exist: %s", outputs_dir)
        return {}

    # Collect all nvidia_*.json files (skip latest_* symlinks / copies)
    groups = {}  # type: Dict[str, List[Tuple[float, Path, dict]]]

    for entry in outputs_dir.iterdir():
        if not entry.is_file():
            continue
        name = entry.name
        if not name.endswith(".json"):
            continue
        if name.startswith("latest_"):
            continue
        bench_key = _classify(name)
        if bench_key is None:
            continue

        data = _load_json_safe(entry)
        if data is None:
            continue

        # Use file mtime as sort key (most reliable when timestamp field
        # isn't standardised across benchmarks).
        mtime = entry.stat().st_mtime
        data["_filename"] = name
        data["_mtime"] = mtime

        groups.setdefault(bench_key, []).append((mtime, entry, data))

    # Sort each group by mtime descending and keep the top N
    result = {}  # type: Dict[str, List[dict]]
    for key, items in groups.items():
        items.sort(key=lambda t: t[0], reverse=True)
        result[key] = [data for _, _, data in items[:max_per_type]]

    return result


def get_latest_per_type(outputs_dir=None) -> dict:
    """Convenience wrapper: return a single latest result dict per type.

    Returns
    -------
    dict
        ``{"hpl": {…}, "stream": {…}, ...}``  (only types with data).
    """
    history = get_benchmark_history(outputs_dir=outputs_dir, max_per_type=1)
    return {k: v[0] for k, v in history.items() if v}
