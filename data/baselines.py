"""
data/baselines.py — Performance baseline validation.

Loads baselines.json and provides pass/fail checking for benchmark results.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_BASELINES_PATH: Path = Path(__file__).resolve().parent.parent / "baselines.json"
_baselines: dict[str, Any] | None = None


def _load_baselines() -> dict[str, Any]:
    global _baselines
    if _baselines is None:
        try:
            _baselines = json.loads(_BASELINES_PATH.read_text())
        except Exception as e:
            logger.warning("Could not load baselines.json: %s", e)
            _baselines = {}
    return _baselines


def get_baselines(bench_type: str) -> dict[str, Any]:
    """Get baseline thresholds for a benchmark type."""
    return _load_baselines().get(bench_type, {})


def check_stress_results(nodes_data: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Check stress test results against baselines.

    Returns: list of {node, metric, value, threshold, status}
    """
    baselines: dict[str, Any] = get_baselines("stress")
    if not baselines:
        return []

    results: list[dict[str, Any]] = []
    for name, sections in nodes_data.items():
        cpu: dict[str, Any] = sections.get("CPU_BENCH", {})
        cpu_p: dict[str, Any] = cpu.get("parsed", {}) if isinstance(cpu, dict) else {}
        disk: dict[str, Any] = sections.get("DISK_BENCH", {})
        disk_p: dict[str, Any] = disk.get("parsed", {}) if isinstance(disk, dict) else {}
        mem: dict[str, Any] = sections.get("MEM_BENCH", {})
        mem_p: dict[str, Any] = mem.get("parsed", {}) if isinstance(mem, dict) else {}

        checks: list[tuple[str, Any]] = [
            ("cpu_multicore_ms", cpu_p.get("cpu_elapsed_ms", 0)),
            ("cpu_singlecore_ms", cpu_p.get("single_core_ms", 0)),
            ("disk_write_mbps", disk_p.get("seq_write_mbps", 0)),
            ("disk_read_mbps", disk_p.get("seq_read_mbps", 0)),
            ("disk_4k_iops", disk_p.get("random_4k_iops", 0)),
            ("mem_512mb_ms", mem_p.get("mem_512mb_throughput_ms", 0)),
        ]

        for metric_key, raw_val in checks:
            baseline: dict[str, Any] | None = baselines.get(metric_key)
            if not baseline:
                continue
            try:
                val: float = float(raw_val)
            except (ValueError, TypeError):
                val = 0

            if "min" in baseline:
                status: str = "PASS" if val >= baseline["min"] else "FAIL"
                threshold: str = f">= {baseline['min']}"
            elif "max" in baseline:
                status = "PASS" if val <= baseline["max"] else "FAIL"
                threshold = f"<= {baseline['max']}"
            else:
                continue

            results.append({
                "node": name,
                "metric": metric_key,
                "value": round(val, 2),
                "threshold": threshold,
                "status": status,
                "description": baseline.get("description", ""),
            })

    return results


def check_stream_results(nodes_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Check STREAM results against baselines."""
    baselines: dict[str, Any] = get_baselines("stream")
    if not baselines:
        return []

    results: list[dict[str, Any]] = []
    metric_map: dict[str, str] = {
        "copy_mbs": "Copy",
        "scale_mbs": "Scale",
        "add_mbs": "Add",
        "triad_mbs": "Triad",
    }

    for name, nd in nodes_data.items():
        if not isinstance(nd, dict):
            continue
        cpu_kernels: dict[str, Any] = nd.get("cpu_kernels", {})
        for metric_key, kernel_name in metric_map.items():
            baseline: dict[str, Any] | None = baselines.get(metric_key)
            if not baseline:
                continue
            try:
                val: float = float(cpu_kernels.get(kernel_name, 0))
            except (ValueError, TypeError):
                val = 0

            min_val: float = baseline.get("min", 0)
            status: str = "PASS" if val >= min_val else "FAIL"
            results.append({
                "node": name,
                "metric": metric_key,
                "value": round(val, 2),
                "threshold": f">= {min_val}",
                "status": status,
                "description": baseline.get("description", ""),
            })

    return results


def check_hpl_results(nodes_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Check HPL results against baselines."""
    baselines: dict[str, Any] = get_baselines("hpl")
    if not baselines:
        return []

    results: list[dict[str, Any]] = []
    gflops_baseline: dict[str, Any] | None = baselines.get("gflops")
    if not gflops_baseline:
        return []

    for name, nd in nodes_data.items():
        if not isinstance(nd, dict):
            continue
        try:
            val: float = float(nd.get("gflops", 0))
        except (ValueError, TypeError):
            val = 0

        min_val: float = gflops_baseline.get("min", 0)
        status: str = "PASS" if val >= min_val else "FAIL"
        results.append({
            "node": name,
            "metric": "gflops",
            "value": round(val, 2),
            "threshold": f">= {min_val}",
            "status": status,
            "description": gflops_baseline.get("description", ""),
        })

    return results


def format_baseline_report(results: list[dict[str, Any]]) -> str:
    """Format baseline check results as a summary string."""
    if not results:
        return "No baselines configured."

    passed: int = sum(1 for r in results if r["status"] == "PASS")
    failed: int = sum(1 for r in results if r["status"] == "FAIL")
    total: int = len(results)

    lines: list[str] = [f"Baseline Check: {passed}/{total} passed, {failed} failed"]

    failures: list[dict[str, Any]] = [r for r in results if r["status"] == "FAIL"]
    if failures:
        lines.append("\nFailed checks:")
        for f in failures:
            lines.append(f"  {f['node']}: {f['metric']} = {f['value']} (expected {f['threshold']})")

    return "\n".join(lines)
