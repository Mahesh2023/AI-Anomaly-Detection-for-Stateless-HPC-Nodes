"""
data/gpu_info.py — GPU hardware summary via the provider abstraction.

Provides a cached ``get_gpu_summary()`` that queries the active
:class:`ClusterProvider` for GPU model, count, memory, and driver
version.  Falls back to stub data when no provider is available or
the query fails (e.g. local dev, CI).
"""
from __future__ import annotations

import logging

from data.cache import cached

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Stub / fallback data returned when nvidia-smi is unreachable
# ---------------------------------------------------------------------------
_STUB_GPU_INFO: dict = {
    "gpu_model": "Unknown (provider unavailable)",
    "gpu_count": 0,
    "gpu_memory": "N/A",
    "driver_version": "N/A",
    "source": "stub",
}


def _query_via_provider() -> dict:
    """Query GPU info through the active ClusterProvider.

    Uses ``provider.get_gpu_summary()`` which is defined as a concrete
    default on :class:`ClusterProvider` (runs ``nvidia-smi`` via
    :meth:`run_command`).  Individual providers may override it.
    """
    from providers.factory import get_provider

    provider = get_provider()
    summary = provider.get_gpu_summary()

    # Validate we got real data (not the "unavailable" fallback)
    if summary.get("source") == "unavailable" or summary.get("gpu_count", 0) == 0:
        raise RuntimeError(
            f"Provider {provider.name} returned no GPU data: {summary}"
        )
    return summary


@cached("gpu_info_summary", ttl_seconds=60)
def get_gpu_summary() -> dict:
    """Return a dict describing the cluster GPUs.

    Tries the active provider first; falls back to cached stub data.

    Keys returned:
        gpu_model        – e.g. "NVIDIA H100 80GB HBM3"
        gpu_count        – int, number of GPUs detected
        gpu_memory       – e.g. "80 GiB"
        driver_version   – e.g. "550.54.15"
        source           – "nvidia-smi" | "stub"
    """
    try:
        info = _query_via_provider()
        logger.info(
            "GPU summary: %s x%d (%s, driver %s)",
            info["gpu_model"], info["gpu_count"],
            info["gpu_memory"], info["driver_version"],
        )
        return info
    except Exception as exc:
        logger.warning("GPU info unavailable, using stub: %s", exc)
        return dict(_STUB_GPU_INFO)
