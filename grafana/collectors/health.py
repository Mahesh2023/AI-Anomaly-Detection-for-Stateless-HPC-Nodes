"""
grafana/collectors/health.py — Collect node health metrics.

Reads the latest health_*.json and produces per-node Prometheus metrics.
Uses shared parsers from the ``data`` package.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from data.parsers import parse_human_gb, parse_uptime_seconds


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def collect_health(outputs_dir: str | Path) -> tuple[list[str], int]:
    """Return (lines, error_count) for health metrics."""
    lines = []
    errs = 0

    health_files = sorted(Path(outputs_dir).glob("health_*.json"), reverse=True)
    health = None
    for hf in health_files:
        try:
            health = json.loads(hf.read_text(errors="replace"))
            break
        except Exception:
            errs += 1

    if not health:
        return lines, errs

    # Cluster totals — emit both legacy hpc_slurm_* and new hpc_cluster_* names
    totals = health.get("totals", {})
    total_nodes = totals.get("total_nodes", 0)
    ok_nodes = totals.get("ok", 0)
    warn_nodes = totals.get("warn_unknown", 0)
    # Legacy metric names (backward compat)
    lines.append(f'hpc_slurm_nodes_total {total_nodes}')
    lines.append(f'hpc_slurm_nodes_ok {ok_nodes}')
    lines.append(f'hpc_slurm_nodes_warn {warn_nodes}')
    # New generic metric names (aliases)
    lines.append(f'hpc_cluster_nodes_total {total_nodes}')
    lines.append(f'hpc_cluster_nodes_ok {ok_nodes}')
    lines.append(f'hpc_cluster_nodes_warn {warn_nodes}')

    for entry in health.get("nodes", []):
        node = entry.get("node", "unknown")
        flags = entry.get("flags", [])
        sections = entry.get("sections", {})

        # Node up/down — check both SLURM-specific and generic scheduler flags
        is_up = 0 if ("slurmd!=active" in flags or "scheduler!=active" in flags
                       or "gpu_error" in flags) else 1
        lines.append(f'hpc_node_up{{node="{node}"}} {is_up}')

        # Active flags
        for flag in flags:
            lines.append(f'hpc_node_flag{{node="{node}",flag="{flag}"}} 1')

        # BASIC section
        basic = sections.get("BASIC", {})
        parsed = basic.get("parsed", {})
        raw = basic.get("raw", "")

        # Load average
        loadavg = parsed.get("loadavg", "")
        if not loadavg:
            m = re.search(r"loadavg=([\d. ]+)", raw)
            if m:
                loadavg = m.group(1)
        if loadavg:
            parts = loadavg.strip().split()
            for i, slot in enumerate(["1m", "5m", "15m"]):
                if i < len(parts):
                    lines.append(
                        f'hpc_node_load{{node="{node}",slot="{slot}"}} '
                        f'{_safe_float(parts[i])}'
                    )

        # Uptime (uses shared parser)
        uptime_str = parsed.get("uptime", "")
        if not uptime_str:
            m = re.search(r"uptime=(.+)", raw)
            if m:
                uptime_str = m.group(1)
        if uptime_str:
            secs = parse_uptime_seconds(uptime_str)
            if secs > 0:
                lines.append(f'hpc_node_uptime_seconds{{node="{node}"}} {secs}')

        # CPU count
        m = re.search(r"CPU\(s\):\s+(\d+)", raw)
        if m:
            lines.append(f'hpc_node_cpu_count{{node="{node}"}} {m.group(1)}')

        # Memory (uses shared parser)
        mem_total = mem_used = mem_free = 0.0
        for sec_key in ("BASIC", "MEMORY"):
            sec = sections.get(sec_key, {})
            sec_raw = sec.get("raw", "")
            for line in sec_raw.splitlines():
                line = line.strip()
                if line.startswith("Mem:"):
                    parts = line.split()
                    if len(parts) >= 4:
                        mem_total = parse_human_gb(parts[1]) or mem_total
                        mem_used = parse_human_gb(parts[2]) or mem_used
                        mem_free = parse_human_gb(parts[3]) or mem_free
                if "MemTotal:" in line:
                    mp = line.split()
                    if len(mp) >= 2:
                        try:
                            mem_total = int(mp[1]) / 1024.0 / 1024.0
                        except ValueError:
                            pass

        if mem_total > 0:
            lines.append(f'hpc_node_memory_total_gb{{node="{node}"}} {mem_total:.2f}')
            lines.append(f'hpc_node_memory_used_gb{{node="{node}"}} {mem_used:.2f}')
            lines.append(f'hpc_node_memory_free_gb{{node="{node}"}} {mem_free:.2f}')

    return lines, errs
