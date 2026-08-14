"""
predictor/health.py — Health-check analysis (rule-based + LLM).
"""
from __future__ import annotations

from typing import Any

from .llm import query as _query_llm


def build_health_summary(cluster_status: dict[str, Any] | None) -> str:
    """Build a concise text summary from cluster status for the LLM."""
    if not cluster_status or not cluster_status.get("nodes"):
        return "No health data available."

    lines = []
    nodes = cluster_status["nodes"]
    job = cluster_status.get("job", {})

    lines.append(f"HPC Cluster Health Report ({len(nodes)} nodes):")
    lines.append(f"Job ID: {job.get('job_id', 'N/A')}")
    lines.append(f"Timestamp: {job.get('timestamp', 'N/A')}")
    lines.append("")

    ok_count = sum(1 for n in nodes.values() if n.get("state") == "OK")
    warn_count = len(nodes) - ok_count
    lines.append(f"Healthy: {ok_count}, Warnings: {warn_count}")
    lines.append("")

    for name, nd in sorted(nodes.items()):
        basic = nd.get("basic", {})
        cpu = nd.get("cpu", {})
        mem = nd.get("memory", {})
        flags = nd.get("flags", [])

        lines.append(f"Node: {name}")
        lines.append(f"  OS: {basic.get('os', 'N/A')}")
        lines.append(f"  CPUs: {cpu.get('cpus', 'N/A')}, Model: {cpu.get('model', 'N/A')}")
        lines.append(f"  Memory Total: {mem.get('total', 'N/A')}, Free: {mem.get('free', 'N/A')}")
        lines.append(f"  Load Avg: {basic.get('loadavg', 'N/A')}")
        lines.append(f"  Uptime: {basic.get('uptime', 'N/A')}")
        lines.append(f"  scheduler: {basic.get('scheduler_active', basic.get('slurmd_active', '?'))}")
        lines.append(f"  CPU Scaling: {cpu.get('scaling_mhz_pct', 'N/A')}")
        if flags:
            lines.append(f"  FLAGS: {', '.join(flags)}")
        lines.append("")

    return "\n".join(lines[:120])


def analyze_health_structured(cluster_status: dict[str, Any] | None) -> dict[str, Any]:
    """Rule-based structured health analysis. Returns dict with per-node findings."""
    if not cluster_status or not cluster_status.get("nodes"):
        return {"cluster_score": 0, "nodes": {}, "findings": [], "summary": "No data"}

    nodes = cluster_status["nodes"]
    node_results = {}
    findings = []
    total_score = 0

    for name, nd in sorted(nodes.items()):
        score = 100
        issues = []
        basic = nd.get("basic", {})
        cpu = nd.get("cpu", {})
        mem = nd.get("memory", {})
        flags = nd.get("flags", [])

        # Check load average
        loadavg_str = basic.get("loadavg", "")
        ncpu = 1
        try:
            ncpu = int(cpu.get("cpus", 1))
        except (ValueError, TypeError):
            pass
        if loadavg_str:
            try:
                load1 = float(loadavg_str.split()[0].rstrip(","))
                ratio = load1 / max(ncpu, 1)
                if ratio > 0.9:
                    score -= 25
                    issues.append(f"High CPU load: {load1:.1f} ({ratio:.0%} of {ncpu} cores)")
                elif ratio > 0.7:
                    score -= 10
                    issues.append(f"Elevated CPU load: {load1:.1f} ({ratio:.0%} of {ncpu} cores)")
            except (ValueError, IndexError):
                pass

        # Check memory
        mem_total = mem.get("total", "")
        mem_free = mem.get("free", "")
        if mem_total and mem_free:
            try:
                def _parse_mem(s):
                    s = s.strip().upper()
                    if "GI" in s: return float(s.replace("GI", "")) * 1024
                    if "MI" in s: return float(s.replace("MI", ""))
                    if "G" in s: return float(s.replace("G", "")) * 1024
                    if "M" in s: return float(s.replace("M", ""))
                    return float(s)
                total_mb = _parse_mem(mem_total)
                free_mb = _parse_mem(mem_free)
                used_pct = (total_mb - free_mb) / max(total_mb, 1) * 100
                if used_pct > 90:
                    score -= 30
                    issues.append(f"Critical memory usage: {used_pct:.0f}% used")
                elif used_pct > 80:
                    score -= 15
                    issues.append(f"High memory usage: {used_pct:.0f}% used")
            except (ValueError, TypeError):
                pass

        # Check flags
        for f in flags:
            fl = f.lower()
            if "error" in fl or "fail" in fl or "down" in fl:
                score -= 20
                issues.append(f"Flag: {f}")
            elif "warn" in fl or "high" in fl:
                score -= 10
                issues.append(f"Flag: {f}")

        # Check slurmd
        slurmd = basic.get("slurmd_active", "")
        if slurmd and "inactive" in str(slurmd).lower():
            score -= 30
            issues.append("slurmd service inactive")

        score = max(0, min(100, score))
        risk = "low" if score >= 80 else ("medium" if score >= 50 else "high")
        node_results[name] = {
            "score": score, "risk": risk, "issues": issues,
            "cpus": ncpu, "mem_total": mem_total,
        }
        total_score += score
        if issues:
            for iss in issues:
                findings.append({"node": name, "type": "health", "severity": risk, "msg": iss})

    cluster_score = round(total_score / max(len(nodes), 1))
    return {
        "cluster_score": cluster_score,
        "nodes": node_results,
        "findings": findings,
        "summary": f"{len(nodes)} nodes analyzed, avg health score: {cluster_score}/100",
    }


def predict_health_issues(cluster_status: dict[str, Any] | None) -> str:
    """Analyze health data and predict potential issues via LLM."""
    summary = build_health_summary(cluster_status)
    prompt = (
        f"Analyze this HPC cluster health data. Write exactly 5 short bullet points:\n\n"
        f"{summary}\n\n"
        f"Write one bullet per topic (no sub-bullets):\n"
        f"- Overall health (one sentence)\n"
        f"- Node at highest risk and why\n"
        f"- Main performance concern\n"
        f"- Top recommended action\n"
        f"- 24h failure risk (low/medium/high + reason)"
    )
    return _query_llm(prompt)
