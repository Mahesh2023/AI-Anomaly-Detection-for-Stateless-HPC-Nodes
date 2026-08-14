"""
data/cluster.py — Full cluster status assembly and historical job summaries.

Combines health-check data with live cluster topology so the dashboard
always reflects the real cluster.  Supports SLURM and other schedulers
through the provider abstraction layer.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

from utils.timing import timed

from .cache import cached
from .health import consolidate_nodes, get_all_health_files, get_latest_health, load_health_json
from .parsers import (
    extract_cpu_info,
    extract_dmesg_errors,
    extract_memory_info,
    extract_network_info,
    extract_node_basic_info,
    extract_storage_info,
    extract_time_sync_info,
)

try:
    from ssh_utils import get_slurm_nodes as _get_slurm_nodes
    _HAS_SSH: bool = True
except ImportError:
    _HAS_SSH = False

logger = logging.getLogger(__name__)


def _live_cluster_nodes() -> dict[str, dict]:
    """Get live node list from the configured cluster provider.

    Returns a dict mapping node name → node metadata dict.
    Falls back to the legacy SSH/SLURM method if the provider is not
    available.
    """
    try:
        from providers.factory import get_provider
        provider = get_provider()
        nodes = provider.get_nodes()
        return {
            node.name: {
                "state": node.state.value,
                "cpus": node.cpus,
                "memory_mb": node.memory_mb,
                "gpus": node.gpus,
                "partition": node.partition,
            }
            for node in nodes
        }
    except Exception:
        # Fallback to old method if provider not available
        try:
            if _HAS_SSH:
                raw = _get_slurm_nodes()
                if raw:
                    return {h: {} for h in (raw if isinstance(raw, list) else raw.split())}
        except Exception:
            pass
        return {}


def _live_slurm_nodes() -> list[str]:
    """Return the current cluster node list (sorted). Returns [] on failure.

    This function is kept for backward compatibility — existing code and
    tests reference it.  Under the hood it delegates to
    ``_live_cluster_nodes()`` first.
    """
    nodes = _live_cluster_nodes()
    if nodes:
        return sorted(nodes.keys())
    # Legacy SSH fallback (already handled inside _live_cluster_nodes,
    # but kept here in case _live_cluster_nodes is mocked).
    if not _HAS_SSH:
        return []
    try:
        return _get_slurm_nodes() or []
    except Exception:
        return []


def _stub_node(name: str) -> dict[str, Any]:
    """Return a minimal node-info dict for a node with no health-check data yet."""
    return {
        "basic": {"node": name, "timestamp": "", "kernel": "", "os": "",
                  "uptime": "", "loadavg": "",
                  "slurmd_active": "unknown",
                  "scheduler_active": "unknown"},
        "cpu": {}, "memory": {}, "network": {}, "storage": {},
        "time_sync": {}, "dmesg_errors": [], "flags": [],
        "state": "OK", "_no_health_data": True,
    }


@timed
@cached("cluster_status", ttl_seconds=15)
def get_full_cluster_status() -> dict[str, Any] | None:
    """
    Load the latest health data, then reconcile against the live cluster
    node list so the dashboard always reflects the real cluster topology.

    Works with SLURM and other schedulers through the provider abstraction.
    """
    health: dict[str, Any] | None = get_latest_health()

    nodes_info: dict[str, dict[str, Any]] = {}
    job_info: dict[str, Any] = {"job_id": None, "batch_host": None, "timestamp": "", "totals": {}}

    if health:
        consolidated: dict[str, dict[str, Any]] = consolidate_nodes(health)
        logger.debug("Consolidated %d nodes from health data", len(consolidated))
        for name, node_data in consolidated.items():
            basic_info = extract_node_basic_info(node_data)
            # Ensure generic scheduler_active field alongside slurmd_active
            if "scheduler_active" not in basic_info:
                basic_info["scheduler_active"] = basic_info.get("slurmd_active", "unknown")
            nodes_info[name] = {
                "basic": basic_info,
                "cpu": extract_cpu_info(node_data),
                "memory": extract_memory_info(node_data),
                "network": extract_network_info(node_data),
                "storage": extract_storage_info(node_data),
                "time_sync": extract_time_sync_info(node_data),
                "dmesg_errors": extract_dmesg_errors(node_data),
                "flags": node_data.get("flags", []),
                "state": "WARN" if node_data.get("flags") else "OK",
            }
        job_info = {
            "job_id": health.get("job_id"),
            "batch_host": health.get("batch_host"),
            "timestamp": health.get("timestamp", ""),
            "totals": health.get("totals", {}),
        }

    # Reconcile against live cluster topology
    live_nodes: list[str] = _live_slurm_nodes()
    if live_nodes:
        live_set: set[str] = set(live_nodes)
        health_set: set[str] = set(nodes_info.keys())
        phantoms: set[str] = health_set - live_set
        new_nodes: list[str] = sorted(live_set - health_set)
        if phantoms:
            logger.debug("Removing %d phantom node(s) not in cluster: %s",
                          len(phantoms), ", ".join(sorted(phantoms)))
        if new_nodes:
            logger.debug("Adding %d stub node(s) from cluster: %s",
                          len(new_nodes), ", ".join(new_nodes))
        for phantom in phantoms:
            del nodes_info[phantom]
        for new_node in new_nodes:
            nodes_info[new_node] = _stub_node(new_node)

    if not nodes_info:
        return None

    return {"job": job_info, "nodes": nodes_info}


@timed
def get_historical_jobs() -> list[dict[str, Any]]:
    """Return a list of job summaries from all health_*.json files."""
    files: list[Path] = get_all_health_files()
    jobs: list[dict[str, Any]] = []
    for f in files:
        data: dict[str, Any] | None = load_health_json(f)
        if data:
            totals: dict[str, Any] = dict(data.get("totals", {}))
            nodes = data.get("nodes", [])
            if isinstance(nodes, list):
                unique: set[str] = {
                    n.get("hostname", n.get("node", ""))
                    for n in nodes if isinstance(n, dict)
                }
                totals["total_nodes"] = len(unique) if unique else len(nodes)

            job_id = data.get("job_id")
            if not job_id:
                m = re.search(r'health_(\d+)\.json', f.name)
                job_id = m.group(1) if m else f.stem

            ts: str = data.get("timestamp") or ""
            if not ts:
                try:
                    ts = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    pass

            jobs.append({
                "job_id": job_id,
                "batch_host": data.get("batch_host"),
                "timestamp": ts,
                "totals": totals,
                "file": f.name,
            })
    return jobs
