"""Provider factory — returns the configured ClusterProvider instance.

Other subagents will flesh out the full implementation.
This stub ensures data/cluster.py and other modules can import
``get_provider()`` without crashing.
"""
from __future__ import annotations

import os

from .base import ClusterProvider

# Module-level cache so we only build the provider once.
_provider_instance: ClusterProvider | None = None


def get_provider() -> ClusterProvider:
    """Return the configured cluster provider (cached singleton).

    Reads ``HPC_CLUSTER_TYPE`` to decide which backend to instantiate.
    Falls back to the SLURM provider by default.

    Raises
    ------
    RuntimeError
        If the requested provider type is unknown or cannot be initialised.
    """
    global _provider_instance
    if _provider_instance is not None:
        return _provider_instance

    cluster_type = os.environ.get("HPC_CLUSTER_TYPE", "slurm").lower()

    if cluster_type == "slurm":
        try:
            from .slurm import SlurmProvider  # type: ignore[import-not-found]
            _provider_instance = SlurmProvider()
        except ImportError:
            raise RuntimeError(
                "SLURM provider requested but providers.slurm module not found. "
                "Ensure the SlurmProvider implementation is available."
            )
    elif cluster_type == "kubernetes":
        try:
            from .kubernetes import KubernetesProvider  # type: ignore[import-not-found]
            _provider_instance = KubernetesProvider()
        except ImportError:
            raise RuntimeError(
                "Kubernetes provider requested but providers.kubernetes module not found."
            )
    elif cluster_type == "standalone":
        try:
            from .standalone import StandaloneProvider  # type: ignore[import-not-found]
            _provider_instance = StandaloneProvider()
        except ImportError:
            raise RuntimeError(
                "Standalone provider requested but providers.standalone module not found."
            )
    else:
        raise RuntimeError(f"Unknown cluster type: {cluster_type!r}")

    return _provider_instance


def reset_provider() -> None:
    """Clear the cached provider (useful for testing)."""
    global _provider_instance
    _provider_instance = None


def get_cluster_type_name() -> str:
    """Return a human-readable name for the current cluster type.

    Safe to call even if the provider is not fully configured — falls
    back to the ``HPC_CLUSTER_TYPE`` env var or ``'Cluster'``.
    """
    try:
        return get_provider().name
    except Exception:
        raw = os.environ.get("HPC_CLUSTER_TYPE", "").strip()
        if raw:
            return raw.upper()
        return "Cluster"
