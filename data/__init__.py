"""
data/ — Structured data loading and parsing for HPC cluster telemetry.

Sub-modules:
    parsers        — Per-node field extractors (CPU, memory, storage, …)
    health         — Health-check JSON loading and node consolidation
    cluster        — Full cluster status assembly + SLURM reconciliation
    loaders        — JSON loaders for perftest, BMC, IB, STREAM results
    cache          — Simple TTL cache for expensive data loading operations
    rotation       — Output file rotation/cleanup
    gpu_info       — GPU hardware summary via nvidia-smi
    nvidia_history — Historical NVIDIA benchmark result loading

All sub-modules are lazy-loaded on first access to avoid importing
heavy dependencies (ssh_utils, subprocess, parsers) at dashboard startup.
"""
from __future__ import annotations

# Public API — importable as ``from data import <name>``
__all__ = [
    # cache
    "cached",
    "clear_all",
    # cluster
    "get_full_cluster_status",
    "get_historical_jobs",
    # health
    "OUTPUTS_DIR",
    "consolidate_nodes",
    "get_all_health_files",
    "get_latest_health",
    "load_health_json",
    # loaders
    "load_latest_bmc_inventory",
    "load_latest_ib_validation",
    "load_latest_perftest",
    "load_latest_stream",
    # parsers
    "extract_cpu_info",
    "extract_dmesg_errors",
    "extract_memory_info",
    "extract_network_info",
    "extract_node_basic_info",
    "extract_storage_info",
    "extract_time_sync_info",
    "parse_human_gb",
    "parse_uptime_seconds",
    # gpu_info
    "get_gpu_summary",
    # nvidia_history
    "get_benchmark_history",
    "get_latest_per_type",
]

# ── Lazy attribute lookup ─────────────────────────────────────────────

_MODULE_MAP: dict[str, tuple[str, str]] = {
    # cache
    "cached":                    (".cache",          "cached"),
    "clear_all":                 (".cache",          "clear_all"),
    # cluster
    "get_full_cluster_status":   (".cluster",        "get_full_cluster_status"),
    "get_historical_jobs":       (".cluster",        "get_historical_jobs"),
    # gpu_info
    "get_gpu_summary":           (".gpu_info",       "get_gpu_summary"),
    # health
    "OUTPUTS_DIR":               (".health",         "OUTPUTS_DIR"),
    "consolidate_nodes":         (".health",         "consolidate_nodes"),
    "get_all_health_files":      (".health",         "get_all_health_files"),
    "get_latest_health":         (".health",         "get_latest_health"),
    "load_health_json":          (".health",         "load_health_json"),
    # loaders
    "load_latest_bmc_inventory": (".loaders",        "load_latest_bmc_inventory"),
    "load_latest_ib_validation": (".loaders",        "load_latest_ib_validation"),
    "load_latest_perftest":      (".loaders",        "load_latest_perftest"),
    "load_latest_stream":        (".loaders",        "load_latest_stream"),
    # nvidia_history
    "get_benchmark_history":     (".nvidia_history",  "get_benchmark_history"),
    "get_latest_per_type":       (".nvidia_history",  "get_latest_per_type"),
    # parsers
    "extract_cpu_info":          (".parsers",        "extract_cpu_info"),
    "extract_dmesg_errors":      (".parsers",        "extract_dmesg_errors"),
    "extract_memory_info":       (".parsers",        "extract_memory_info"),
    "extract_network_info":      (".parsers",        "extract_network_info"),
    "extract_node_basic_info":   (".parsers",        "extract_node_basic_info"),
    "extract_storage_info":      (".parsers",        "extract_storage_info"),
    "extract_time_sync_info":    (".parsers",        "extract_time_sync_info"),
    "parse_human_gb":            (".parsers",        "parse_human_gb"),
    "parse_uptime_seconds":      (".parsers",        "parse_uptime_seconds"),
}


def __getattr__(name: str):
    if name in _MODULE_MAP:
        submod, attr = _MODULE_MAP[name]
        import importlib
        mod = importlib.import_module(submod, __name__)
        val = getattr(mod, attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
