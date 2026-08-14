"""
predictor/bmc.py — BMC/iDRAC hardware analysis (rule-based + LLM).
"""
from __future__ import annotations

from typing import Any

from .llm import query as _query_llm


def build_bmc_summary(bmc_data: dict[str, Any] | None) -> str:
    """Build a concise text summary of BMC/iDRAC data for the LLM."""
    if not bmc_data or not bmc_data.get("nodes"):
        return "No BMC/iDRAC inventory data available."

    lines = []
    lines.append(f"BMC/iDRAC Inventory Report ({bmc_data.get('total_nodes', 0)} nodes):")
    lines.append(f"Reachable: {bmc_data.get('reachable_nodes', 0)}, "
                 f"Unreachable: {bmc_data.get('unreachable_nodes', 0)}")
    lines.append(f"BIOS versions: {', '.join(bmc_data.get('unique_bios_versions', []))}")
    lines.append(f"iDRAC versions: {', '.join(bmc_data.get('unique_idrac_versions', []))}")

    health_issues = bmc_data.get("health_issues", [])
    if health_issues:
        lines.append(f"Health issues ({len(health_issues)}):")
        for h in health_issues[:10]:
            lines.append(f"  - {h['node']}: {h['issue']}")
    lines.append("")

    for n in bmc_data.get("nodes", []):
        hostname = n["hostname"]
        if n.get("status") != "ok":
            lines.append(f"Node: {hostname} — UNREACHABLE")
            continue
        sys_info = n.get("system", {})
        idrac = n.get("idrac", {})
        lines.append(f"Node: {hostname}")
        lines.append(f"  Model: {sys_info.get('model', '?')} | Serial: {sys_info.get('serial_number', '?')}")
        lines.append(f"  BIOS: {sys_info.get('bios_version', '?')} | iDRAC FW: {idrac.get('idrac_firmware', '?')}")
        lines.append(f"  CPU: {sys_info.get('cpu_model', '?')} ({sys_info.get('cpu_cores', '?')} cores)")
        lines.append(f"  RAM: {sys_info.get('memory_gib', '?')} GiB | Power: {sys_info.get('power_state', '?')}")
        lines.append(f"  Health: {sys_info.get('system_health_rollup', '?')} | "
                     f"CPU: {sys_info.get('cpu_health', '?')} | Mem: {sys_info.get('memory_health', '?')}")
        fw_list = n.get("firmware", [])
        bad_fw = [fw for fw in fw_list if fw.get("health", "OK") != "OK"]
        old_fw = [fw for fw in fw_list if fw.get("release_date", "")[:4] < "2025"]
        lines.append(f"  Firmware: {len(fw_list)} components, {len(bad_fw)} unhealthy, "
                     f"{len(old_fw)} older than 2025")
        if bad_fw:
            for fw in bad_fw[:3]:
                lines.append(f"    UNHEALTHY: {fw.get('name', '?')} v{fw.get('version', '?')} "
                             f"({fw.get('health')})")
        lines.append("")

    return "\n".join(lines[:150])


def analyze_bmc_structured(bmc_data: dict[str, Any] | None) -> dict[str, Any]:
    """Rule-based structured BMC/iDRAC analysis."""
    if not bmc_data or not bmc_data.get("nodes"):
        return {"score": 0, "nodes": {}, "findings": [], "firmware_risks": [],
                "summary": "No BMC data"}

    nodes = bmc_data["nodes"]
    findings = []
    firmware_risks = []
    node_results = {}
    total_score = 0

    fw_versions = {}
    reachable_nodes = [n for n in nodes if n.get("status") == "ok"]

    for n in reachable_nodes:
        hostname = n["hostname"]
        for fw in n.get("firmware", []):
            comp = fw.get("name", fw.get("component", ""))
            ver = fw.get("version", "?")
            fw_versions.setdefault(comp, {}).setdefault(ver, []).append(hostname)

    mismatched_components = []
    for comp, ver_map in fw_versions.items():
        if len(ver_map) > 1:
            mismatched_components.append({
                "component": comp,
                "versions": {v: nodes_list for v, nodes_list in ver_map.items()},
            })
            firmware_risks.append({
                "type": "version_mismatch", "severity": "medium",
                "component": comp,
                "msg": f"{comp}: {len(ver_map)} different versions across nodes",
            })

    for n in nodes:
        hostname = n["hostname"]
        status = n.get("status", "")
        score = 100
        issues = []

        if status != "ok":
            score = 0
            issues.append("BMC/iDRAC unreachable")
            findings.append({"node": hostname, "type": "bmc", "severity": "high",
                             "msg": "BMC/iDRAC unreachable — cannot monitor hardware"})
            node_results[hostname] = {"score": score, "risk": "high", "issues": issues}
            total_score += score
            continue

        sys_info = n.get("system", {})
        idrac = n.get("idrac", {})

        health = sys_info.get("system_health_rollup", "OK")
        if health == "Critical":
            score -= 40
            issues.append("System health: Critical")
            findings.append({"node": hostname, "type": "bmc", "severity": "high",
                             "msg": "iDRAC reports system health CRITICAL"})
        elif health == "Warning":
            score -= 20
            issues.append("System health: Warning")
            findings.append({"node": hostname, "type": "bmc", "severity": "medium",
                             "msg": "iDRAC reports system health WARNING"})

        cpu_health = sys_info.get("cpu_health", "OK")
        if cpu_health != "OK":
            score -= 25
            issues.append(f"CPU health: {cpu_health}")
            findings.append({"node": hostname, "type": "bmc", "severity": "high",
                             "msg": f"CPU subsystem health: {cpu_health}"})

        mem_health = sys_info.get("memory_health", "OK")
        if mem_health != "OK":
            score -= 25
            issues.append(f"Memory health: {mem_health}")
            findings.append({"node": hostname, "type": "bmc", "severity": "high",
                             "msg": f"Memory subsystem health: {mem_health}"})

        idrac_health = idrac.get("idrac_health", "OK")
        if idrac_health != "OK":
            score -= 15
            issues.append(f"iDRAC health: {idrac_health}")

        power = sys_info.get("power_state", "On")
        if power != "On":
            score -= 50
            issues.append(f"Power state: {power}")
            findings.append({"node": hostname, "type": "bmc", "severity": "high",
                             "msg": f"Node powered {power} — not operational"})

        bad_fw = [fw for fw in n.get("firmware", []) if fw.get("health", "OK") != "OK"]
        if bad_fw:
            score -= 10 * len(bad_fw)
            for fw in bad_fw:
                issues.append(f"Firmware unhealthy: {fw.get('name', '?')} ({fw.get('health')})")
                findings.append({"node": hostname, "type": "bmc", "severity": "medium",
                                 "msg": f"Firmware {fw.get('name', '?')} health: {fw.get('health')}"})

        score = max(0, min(100, score))
        risk = "low" if score >= 80 else ("medium" if score >= 50 else "high")
        node_results[hostname] = {
            "score": score, "risk": risk, "issues": issues,
            "model": sys_info.get("model", "?"),
            "bios": sys_info.get("bios_version", "?"),
            "idrac_fw": idrac.get("idrac_firmware", "?"),
            "cpu": sys_info.get("cpu_model", "?"),
            "memory_gib": sys_info.get("memory_gib", 0),
            "health_rollup": health,
        }
        total_score += score

    n_total = len(nodes)
    cluster_score = round(total_score / max(n_total, 1))
    unreachable = bmc_data.get("unreachable_nodes", 0)

    return {
        "score": cluster_score,
        "nodes": node_results,
        "findings": findings,
        "firmware_risks": firmware_risks,
        "mismatched_components": len(mismatched_components),
        "total_nodes": n_total,
        "reachable": bmc_data.get("reachable_nodes", 0),
        "unreachable": unreachable,
        "unique_bios": bmc_data.get("unique_bios_versions", []),
        "unique_idrac": bmc_data.get("unique_idrac_versions", []),
        "summary": f"{n_total} nodes, {unreachable} unreachable, BMC health score: {cluster_score}/100",
    }


def predict_bmc_health(bmc_data: dict[str, Any] | None) -> str:
    """Analyze BMC/iDRAC inventory via LLM."""
    summary = build_bmc_summary(bmc_data)
    prompt = (
        f"Analyze this Dell iDRAC/BMC hardware inventory from an HPC cluster. "
        f"Write exactly 6 short bullet points:\n\n"
        f"{summary}\n\n"
        f"Write one bullet per topic (no sub-bullets):\n"
        f"- Overall hardware fleet health rating\n"
        f"- Any nodes with Critical health status\n"
        f"- Firmware version consistency\n"
        f"- Outdated firmware components\n"
        f"- Hardware failure prediction for next 30 days\n"
        f"- Top recommended maintenance action"
    )
    return _query_llm(prompt, max_tokens=400)
