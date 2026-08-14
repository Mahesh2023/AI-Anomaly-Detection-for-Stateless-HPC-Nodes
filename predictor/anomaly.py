"""
predictor/anomaly.py — Anomaly injection for demo/simulation.
"""
from __future__ import annotations

import copy
from typing import Any


def inject_anomalies(cluster_status: dict[str, Any] | None, stress_data: dict[str, Any] | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Inject realistic anomalies into copies of cluster/stress data for demo.

    Simulates 5 real-world HPC failure scenarios:
    1. Memory exhaustion on node3 (95% used, OOM risk)
    2. CPU overload on node5 (load > 2x cores, runaway job)
    3. slurmd crash on node4 (service down, node unreachable by scheduler)
    4. Hardware errors on node7 (ECC memory errors in dmesg)
    5. Degraded disk I/O on node8 (failing drive, 60% slower)
    """
    c = copy.deepcopy(cluster_status) if cluster_status else None
    s = copy.deepcopy(stress_data) if stress_data else None

    if c and c.get("nodes"):
        nodes = c["nodes"]

        target = next((n for n in nodes if "node3" in n), None)
        if target:
            nd = nodes[target]
            nd["memory"]["total"] = "503Gi"
            nd["memory"]["free"] = "24Gi"
            nd["memory"]["available"] = "28Gi"
            nd["memory"]["total_gb"] = 503
            nd["memory"]["free_gb"] = 24
            nd["memory"]["available_gb"] = 28
            nd.setdefault("flags", []).append("mem_pressure_high")

        target = next((n for n in nodes if "node5" in n), None)
        if target:
            nd = nodes[target]
            ncpu = nd["cpu"].get("cpus", 112)
            try:
                ncpu = int(ncpu)
            except (ValueError, TypeError):
                ncpu = 112
            nd["basic"]["loadavg"] = f"{ncpu * 2.3:.2f} {ncpu * 2.1:.2f} {ncpu * 1.8:.2f}"
            nd.setdefault("flags", []).append("high_load")

        target = next((n for n in nodes if "node4" in n), None)
        if target:
            nd = nodes[target]
            nd["basic"]["slurmd_active"] = "inactive (dead)"
            nd["state"] = "WARN"
            nd.setdefault("flags", []).append("slurmd!=active")

        target = next((n for n in nodes if "node7" in n), None)
        if target:
            nd = nodes[target]
            nd["dmesg_errors"] = [
                "[  142.891] mce: [Hardware Error]: Machine check events logged",
                "[  142.892] EDAC MC0: 1 CE on DIMM A1 (channel:0 slot:0)",
                "[  142.893] EDAC MC0: 1 CE on DIMM A1 (channel:0 slot:0)",
                "[  143.001] mce: [Hardware Error]: CPU 45 bank 9",
                "[  198.445] EDAC MC0: 4 CE on DIMM B2 (channel:1 slot:1)",
            ]
            nd.setdefault("flags", []).append("ecc_error")
            nd.setdefault("flags", []).append("mce_error")

    if s and s.get("nodes"):
        snodes = s["nodes"]

        target = next((n for n in snodes if "node8" in n), None)
        if target:
            nd = snodes[target]
            disk = nd.get("DISK_BENCH", {})
            p = disk.get("parsed", {})
            try:
                p["seq_write_mbps"] = str(round(float(p.get("seq_write_mbps", 3000)) * 0.4, 1))
                p["seq_read_mbps"] = str(round(float(p.get("seq_read_mbps", 5000)) * 0.4, 1))
                p["random_4k_iops"] = str(round(int(p.get("random_4k_iops", 1100)) * 0.3))
            except (ValueError, TypeError, KeyError):
                pass
            cpu = nd.get("CPU_BENCH", {})
            cp = cpu.get("parsed", {})
            try:
                cp["cpu_elapsed_ms"] = str(int(int(cp.get("cpu_elapsed_ms", 42000)) * 1.8))
                cp["single_core_ms"] = str(int(int(cp.get("single_core_ms", 9500)) * 1.6))
            except (ValueError, TypeError, KeyError):
                pass

    return c, s
