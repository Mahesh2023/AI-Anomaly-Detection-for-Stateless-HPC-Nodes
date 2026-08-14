"""
data/parsers.py — Per-node field extractors.

Each function takes a consolidated *node_data* dict (as produced by
``data.health.consolidate_nodes``) and returns structured info.
"""

from __future__ import annotations

import re
from typing import Any

# ── Internal helpers ─────────────────────────────────────────────────────

def _all_raw_text(node_data: dict[str, Any]) -> str:
    """Concatenate raw text from ALL sections for broad searching."""
    return "\n".join(
        sec.get("raw", "")
        for sec in node_data.get("sections", {}).values()
        if sec.get("raw")
    )


def _parse_human_to_gb(val_str: str) -> float:
    """Parse human-readable memory like '503Gi', '7.5Gi', '252G' to float GB."""
    m = re.match(r"([\d.]+)\s*(Gi|G|Mi|M|Ti|T)", val_str)
    if not m:
        return 0
    num: float = float(m.group(1))
    unit: str = m.group(2)
    if unit in ("Gi", "G"):
        return round(num, 1)
    elif unit in ("Mi", "M"):
        return round(num / 1024, 1)
    elif unit in ("Ti", "T"):
        return round(num * 1024, 1)
    return 0


# ── Extractors ───────────────────────────────────────────────────────────

def extract_node_basic_info(node_data: dict[str, Any]) -> dict[str, str]:
    """Extract parsed BASIC info from a consolidated node entry."""
    basic: dict[str, Any] = node_data.get("sections", {}).get("BASIC", {})
    parsed: dict[str, str] = basic.get("parsed", {})
    all_raw: str = _all_raw_text(node_data)

    def _find_kv(key: str, fallback: str = "") -> str:
        val: str = parsed.get(key, "")
        if val:
            return val
        m = re.search(rf'^{re.escape(key)}=(.+)$', all_raw, re.M)
        return m.group(1).strip() if m else fallback

    info = {
        "node": _find_kv("node", node_data.get("node", "unknown")),
        "timestamp": _find_kv("timestamp"),
        "kernel": _find_kv("kernel"),
        "os": _find_kv("os"),
        "uptime": _find_kv("uptime"),
        "loadavg": _find_kv("loadavg"),
        "slurmd_active": _find_kv("slurmd_active", "unknown"),
    }
    # Generic scheduler status alias
    info["scheduler_active"] = info.get("slurmd_active", "unknown")
    return info


def extract_memory_info(node_data: dict[str, Any]) -> dict[str, Any]:
    """Parse memory info from ALL section raw texts."""
    all_raw: str = _all_raw_text(node_data)
    info: dict[str, Any] = {"total": "", "used": "", "free": "", "available": ""}

    for line in all_raw.splitlines():
        line = line.strip()
        if line.startswith("Mem:"):
            parts: list[str] = line.split()
            if len(parts) >= 4:
                info["total"] = parts[1]
                info["used"] = parts[2]
                info["free"] = parts[3]
            if len(parts) >= 7:
                info["available"] = parts[6]
            break

    for line in all_raw.splitlines():
        if "MemTotal:" in line:
            parts = line.split()
            if len(parts) >= 2:
                try:
                    kb: int = int(parts[1])
                    info["total_gb"] = round(kb / 1024 / 1024, 1)
                except ValueError:
                    pass
        if "MemFree:" in line:
            parts = line.split()
            if len(parts) >= 2:
                try:
                    kb = int(parts[1])
                    info["free_gb"] = round(kb / 1024 / 1024, 1)
                except ValueError:
                    pass
        if "MemAvailable:" in line:
            parts = line.split()
            if len(parts) >= 2:
                try:
                    kb = int(parts[1])
                    info["available_gb"] = round(kb / 1024 / 1024, 1)
                except ValueError:
                    pass

    if "total_gb" not in info and info["total"]:
        info["total_gb"] = _parse_human_to_gb(info["total"])
    if "free_gb" not in info and info["free"]:
        info["free_gb"] = _parse_human_to_gb(info["free"])
    if "available_gb" not in info and info["available"]:
        info["available_gb"] = _parse_human_to_gb(info["available"])

    return info


def extract_cpu_info(node_data: dict[str, Any]) -> dict[str, str]:
    """Parse CPU info from ALL section raw texts."""
    all_raw: str = _all_raw_text(node_data)

    info: dict[str, str] = {
        "cpus": "", "model": "", "sockets": "", "cores_per_socket": "",
        "threads_per_core": "", "cpu_max_mhz": "", "cpu_min_mhz": "",
        "scaling_mhz_pct": "", "architecture": "", "l3_cache": "", "numa_nodes": "",
    }

    _fields: dict[str, str] = {
        "CPU(s):": "cpus", "Model name:": "model", "Socket(s):": "sockets",
        "Core(s) per socket:": "cores_per_socket", "Thread(s) per core:": "threads_per_core",
        "CPU max MHz:": "cpu_max_mhz", "CPU min MHz:": "cpu_min_mhz",
        "CPU(s) scaling MHz:": "scaling_mhz_pct", "Architecture:": "architecture",
        "L3 cache:": "l3_cache", "NUMA node(s):": "numa_nodes",
    }

    for line in all_raw.splitlines():
        stripped: str = line.strip()
        for prefix, key in _fields.items():
            if stripped.startswith(prefix) and not info[key]:
                info[key] = stripped.split(":", 1)[1].strip()
                break

    return info


def extract_network_info(node_data: dict[str, Any]) -> dict[str, Any]:
    """Parse network interfaces from ALL section raw texts."""
    all_raw: str = _all_raw_text(node_data)
    interfaces: list[dict[str, str]] = []

    ip_pattern: re.Pattern[str] = re.compile(r'^(\S+)\s+(UP|DOWN|UNKNOWN)\s+(.*)', re.M)
    seen_ifaces: set[str] = set()
    for m in ip_pattern.finditer(all_raw):
        iface: str = m.group(1)
        state: str = m.group(2)
        addrs: str = m.group(3).strip()
        ip_addr: str = ""
        if addrs:
            ip_m = re.search(r'(\d+\.\d+\.\d+\.\d+/\d+)', addrs)
            if ip_m:
                ip_addr = ip_m.group(1)
        if iface not in seen_ifaces:
            seen_ifaces.add(iface)
            interfaces.append({"interface": iface, "state": state, "ip": ip_addr})

    ib_info: dict[str, Any] = {}
    if "InfiniBand" in all_raw or "ibp" in all_raw:
        ib_info["present"] = True
        fw_m = re.search(r'fw_ver:\s+(\S+)', all_raw)
        if fw_m:
            ib_info["firmware"] = fw_m.group(1)
        state_m = re.search(r'state:\s+(PORT_\w+)', all_raw)
        if state_m:
            ib_info["port_state"] = state_m.group(1)
    else:
        ib_info["present"] = False

    return {"interfaces": interfaces, "infiniband": ib_info}


def extract_storage_info(node_data: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Parse storage/filesystem info from ALL section raw texts."""
    all_raw: str = _all_raw_text(node_data)
    filesystems: list[dict[str, str]] = []
    block_devices: list[dict[str, str]] = []
    seen_mounts: set[str] = set()
    seen_devs: set[str] = set()

    fs_pattern: re.Pattern[str] = re.compile(
        r'^(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\d+%)\s+(\S+)$', re.M
    )
    for m in fs_pattern.finditer(all_raw):
        mount: str = m.group(7)
        if mount not in seen_mounts and m.group(1) != "Filesystem":
            seen_mounts.add(mount)
            filesystems.append({
                "filesystem": m.group(1), "type": m.group(2), "size": m.group(3),
                "used": m.group(4), "avail": m.group(5), "use_pct": m.group(6),
                "mount": mount,
            })

    blk_pattern: re.Pattern[str] = re.compile(r'^([\w\-├─└]+)\s+(disk|part|lvm)\s+(\S+)', re.M)
    for m in blk_pattern.finditer(all_raw):
        name: str = m.group(1).lstrip("├─└")
        if name not in seen_devs:
            seen_devs.add(name)
            block_devices.append({"name": name, "type": m.group(2), "size": m.group(3)})

    return {"filesystems": filesystems, "block_devices": block_devices}


def extract_time_sync_info(node_data: dict[str, Any]) -> dict[str, str]:
    """Parse chrony/NTP info from ALL section raw texts."""
    all_raw: str = _all_raw_text(node_data)
    info: dict[str, str] = {}
    _keys: set[str] = {
        "Reference ID", "Stratum", "System time", "Last offset",
        "RMS offset", "Frequency", "Root delay", "Root dispersion",
        "Leap status", "Update interval", "Ref time (UTC)",
    }
    for line in all_raw.splitlines():
        stripped: str = line.strip()
        if ":" in stripped:
            key, _, val = stripped.partition(":")
            if key.strip() in _keys:
                info[key.strip()] = val.strip()
    return info


def extract_dmesg_errors(node_data: dict[str, Any]) -> list[str]:
    """Extract notable dmesg errors from ALL section raw texts."""
    all_raw: str = _all_raw_text(node_data)
    errors: list[str] = []
    for line in all_raw.splitlines():
        stripped: str = line.strip()
        if stripped and not stripped.startswith("[") and len(stripped) > 10 and re.match(r'^\d{4}-\d{2}-\d{2}', stripped):
            errors.append(stripped)
    return errors[-20:]


# ── Uptime parser (shared with metrics exporter) ────────────────────────

def parse_uptime_seconds(raw_str: str) -> int:
    """Convert 'up 1 week, 17 hours, 13 minutes' -> approx seconds."""
    total: int = 0
    for m in re.finditer(r"(\d+)\s+(week|day|hour|minute|second)", raw_str):
        val: int = int(m.group(1))
        unit: str = m.group(2)
        if unit.startswith("week"):
            total += val * 7 * 86400
        elif unit.startswith("day"):
            total += val * 86400
        elif unit.startswith("hour"):
            total += val * 3600
        elif unit.startswith("minute"):
            total += val * 60
        else:
            total += val
    return total


def parse_human_gb(s: str | Any) -> float:
    """'503Gi' / '252G' / '2.0G' -> float GiB.  Public version of _parse_human_to_gb."""
    return float(_parse_human_to_gb(str(s)))
