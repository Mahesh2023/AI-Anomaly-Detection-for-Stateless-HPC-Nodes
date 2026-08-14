"""
data/rotation.py — Output file rotation/cleanup.
"""

from __future__ import annotations

import logging
from pathlib import Path

from settings import MAX_RESULTS_PER_TYPE, OUTPUTS_DIR

logger = logging.getLogger(__name__)

_BENCHMARK_PREFIXES: list[str] = [
    "stress_", "stream_", "hpl_", "health_", "perftest_",
    "max_power_", "nvidia_hpl_", "nvidia_hpcg_", "nvidia_nccl_",
    "nvidia_osu_", "nvidia_stream_", "nvidia_hpl_mxp_",
]


def cleanup_old_results(outputs_dir: str | Path | None = None, max_per_type: int | None = None) -> int:
    """Remove old benchmark result files, keeping the newest N per type.

    Parameters
    ----------
    outputs_dir : str or Path, optional
        Directory to scan.  Defaults to ``settings.OUTPUTS_DIR``.
    max_per_type : int, optional
        Maximum files to keep per benchmark prefix.
        Defaults to ``settings.MAX_RESULTS_PER_TYPE``.

    Returns
    -------
    int
        Number of files removed.
    """
    out_dir: Path = Path(outputs_dir) if outputs_dir else OUTPUTS_DIR
    max_keep: int = max_per_type or MAX_RESULTS_PER_TYPE
    removed: int = 0

    if not out_dir.is_dir():
        logger.debug("Output directory %s does not exist; skipping rotation", out_dir)
        return removed

    for prefix in _BENCHMARK_PREFIXES:
        files: list[Path] = sorted(
            out_dir.glob(f"{prefix}*.json"),
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )
        # Skip latest_*.json symlinks
        files = [f for f in files if not f.name.startswith("latest_")]

        if len(files) > max_keep:
            for old in files[max_keep:]:
                try:
                    old.unlink()
                    removed += 1
                    logger.info("Rotated old result: %s", old.name)
                except OSError as e:
                    logger.warning("Failed to remove %s: %s", old, e)

    if removed:
        logger.info("Output rotation: removed %d old result files", removed)
    return removed
