"""
predictor/stress.py — Stress-test analysis (rule-based + LLM).
"""
from __future__ import annotations

from typing import Any

from .llm import query as _query_llm


def build_stress_summary(stress_data: dict[str, Any] | None) -> str:
    """Build a concise text summary from stress test data."""
    if not stress_data or not stress_data.get("nodes"):
        return "No stress test data available."

    lines = []
    lines.append(f"Stress Test Results (Job {stress_data.get('job_id', 'N/A')}):")
    lines.append(f"Timestamp: {stress_data.get('timestamp', 'N/A')}")
    lines.append(f"Nodes tested: {stress_data.get('node_count', 0)}")
    lines.append("")

    for name, sections in sorted(stress_data.get("nodes", {}).items()):
        lines.append(f"Node: {name}")
        for sec_name, sec_data in sections.items():
            parsed = sec_data.get("parsed", {}) if isinstance(sec_data, dict) else {}
            if parsed:
                lines.append(f"  [{sec_name}]")
                for k, v in list(parsed.items())[:8]:
                    lines.append(f"    {k}: {v}")
        lines.append("")

    return "\n".join(lines[:120])


def analyze_stress_structured(stress_data: dict[str, Any] | None) -> dict[str, Any]:
    """Rule-based structured stress test analysis."""
    if not stress_data or not stress_data.get("nodes"):
        return {"nodes": {}, "findings": [], "outliers": []}

    raw_nodes = stress_data["nodes"]
    node_metrics = {}
    all_cpu, all_disk_w, all_disk_r, all_iops, all_mem = [], [], [], [], []

    for name, sections in sorted(raw_nodes.items()):
        cpu_p = sections.get("CPU_BENCH", {}).get("parsed", {})
        disk_p = sections.get("DISK_BENCH", {}).get("parsed", {})
        mem_p = sections.get("MEM_BENCH", {}).get("parsed", {})
        info_p = sections.get("STRESS_INFO", {}).get("parsed", {})

        try: cpu_ms = int(cpu_p.get("cpu_elapsed_ms", 0))
        except (ValueError, TypeError): cpu_ms = 0
        try: single_ms = int(cpu_p.get("single_core_ms", 0))
        except (ValueError, TypeError): single_ms = 0
        try: w_mbps = float(disk_p.get("seq_write_mbps", 0))
        except (ValueError, TypeError): w_mbps = 0
        try: r_mbps = float(disk_p.get("seq_read_mbps", 0))
        except (ValueError, TypeError): r_mbps = 0
        try: iops = int(disk_p.get("random_4k_iops", 0))
        except (ValueError, TypeError): iops = 0
        try: mem_ms = int(mem_p.get("mem_512mb_throughput_ms", 0))
        except (ValueError, TypeError): mem_ms = 0

        node_metrics[name] = {
            "cpu_ms": cpu_ms, "single_ms": single_ms,
            "write_mbps": w_mbps, "read_mbps": r_mbps,
            "iops": iops, "mem_ms": mem_ms,
            "ncpu": info_p.get("ncpu", "?"),
        }
        if cpu_ms > 0: all_cpu.append(cpu_ms)
        if w_mbps > 0: all_disk_w.append(w_mbps)
        if r_mbps > 0: all_disk_r.append(r_mbps)
        if iops > 0: all_iops.append(iops)
        if mem_ms > 0: all_mem.append(mem_ms)

    findings = []
    outliers = []

    def _median(lst):
        s = sorted(lst)
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2 if n else 0

    med_cpu = _median(all_cpu)
    med_dw = _median(all_disk_w)
    med_dr = _median(all_disk_r)
    med_iops = _median(all_iops)

    for name, m in node_metrics.items():
        node_issues = []
        if med_cpu and m["cpu_ms"] > med_cpu * 1.2:
            node_issues.append(f"CPU {m['cpu_ms']}ms is {((m['cpu_ms']/med_cpu)-1)*100:.0f}% slower than median")
        if med_dw and m["write_mbps"] < med_dw * 0.8:
            node_issues.append(f"Disk write {m['write_mbps']:.0f}MB/s is below median {med_dw:.0f}MB/s")
        if med_dr and m["read_mbps"] < med_dr * 0.8:
            node_issues.append(f"Disk read {m['read_mbps']:.0f}MB/s is below median {med_dr:.0f}MB/s")
        if med_iops and m["iops"] < med_iops * 0.8:
            node_issues.append(f"IOPS {m['iops']} is below median {med_iops:.0f}")
        if node_issues:
            outliers.append(name)
            for iss in node_issues:
                findings.append({"node": name, "type": "stress", "severity": "medium", "msg": iss})

    return {
        "nodes": node_metrics,
        "findings": findings,
        "outliers": outliers,
        "medians": {
            "cpu_ms": round(med_cpu),
            "disk_write_mbps": round(med_dw, 1),
            "disk_read_mbps": round(med_dr, 1),
            "iops": round(med_iops),
        },
    }


def predict_stress_results(stress_data: dict[str, Any] | None) -> str:
    """Analyze stress test results via LLM."""
    summary = build_stress_summary(stress_data)
    prompt = (
        f"Analyze these HPC stress test results. Write exactly 4 short bullet points:\n\n"
        f"{summary}\n\n"
        f"Write one bullet per topic (no sub-bullets):\n"
        f"- Best and worst performing node\n"
        f"- Any hardware concern spotted\n"
        f"- Cluster is balanced or unbalanced?\n"
        f"- One capacity planning suggestion"
    )
    return _query_llm(prompt, max_tokens=300)
