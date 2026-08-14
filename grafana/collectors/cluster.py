"""Cluster-level Prometheus metrics collected via the provider abstraction.

Exposes:
    hpc_cluster_type{type="..."} 1
    hpc_cluster_nodes_total{pool="..."} N
    hpc_cluster_nodes_available{pool="..."} N
    hpc_cluster_healthy 1/0
    hpc_cluster_pools_total N
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def collect_cluster_metrics() -> tuple[list[str], int]:
    """Collect cluster-level metrics via the provider.

    Returns:
        (lines, error_count) — list of Prometheus text lines and error count.
    """
    lines: list[str] = []
    errors = 0

    try:
        from providers.factory import get_provider
        provider = get_provider()

        # Cluster type gauge
        ct = provider.cluster_type.value
        lines.append(f'hpc_cluster_type{{type="{ct}"}} 1')

        # Health
        try:
            healthy = 1 if provider.is_healthy() else 0
        except Exception:
            healthy = 0
        lines.append(f"hpc_cluster_healthy {healthy}")

        # Resource pools
        try:
            pools = provider.get_resource_pools()
            lines.append(f"hpc_cluster_pools_total {len(pools)}")
            for pool in pools:
                name = pool.name
                lines.append(f'hpc_cluster_nodes_total{{pool="{name}"}} {pool.total_nodes}')
                lines.append(f'hpc_cluster_nodes_available{{pool="{name}"}} {pool.available_nodes}')
                if pool.total_cpus:
                    lines.append(f'hpc_cluster_cpus_total{{pool="{name}"}} {pool.total_cpus}')
                if pool.total_gpus:
                    lines.append(f'hpc_cluster_gpus_total{{pool="{name}"}} {pool.total_gpus}')
        except Exception:
            errors += 1

        # Node states
        try:
            nodes = provider.get_nodes()
            state_counts: dict[str, int] = {}
            for node in nodes:
                state = node.state.value
                state_counts[state] = state_counts.get(state, 0) + 1
            for state, count in state_counts.items():
                lines.append(f'hpc_cluster_nodes_by_state{{state="{state}"}} {count}')
        except Exception:
            errors += 1

    except Exception:
        errors += 1

    return lines, errors
