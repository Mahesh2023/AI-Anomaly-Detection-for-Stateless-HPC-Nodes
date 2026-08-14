#!/usr/bin/env python3
"""
Collect BMC/iDRAC inventory from all cluster nodes via Redfish API.

Flow:
  1. SSH to omnia_core to read pxe_mapping_file.csv for BMC IPs
  2. For each SLURM node, query iDRAC Redfish endpoints:
     - /redfish/v1/Systems/System.Embedded.1  (system info, BIOS, health)
     - /redfish/v1/Managers/iDRAC.Embedded.1  (iDRAC firmware)
     - /redfish/v1/UpdateService/FirmwareInventory (all firmware components)
  3. Save structured JSON to outputs/bmc_inventory_<timestamp>.json
"""
from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

from ssh_utils import get_bmc_mapping, redfish_get

logger = logging.getLogger(__name__)

from settings import OUTPUTS_DIR

# Firmware components we specifically care about
KEY_FIRMWARE_PATTERNS = [
    ("BIOS", "BIOS"),
    ("iDRAC", "iDRAC"),
    ("InfiniBand", "InfiniBand"),
    ("NIC.Integrated", "NIC"),
    ("NIC.Embedded", "NIC"),
    ("PSU", "PSU"),
    ("RAID", "RAID"),
    ("BOSS", "BOSS"),
    ("CPLD", "CPLD"),
    ("TPM", "TPM"),
    ("ServiceModule", "ServiceModule"),
    ("Disk.Direct", "Disk"),
]


def fetch_bmc_mapping() -> list[dict[str, str]]:
    """Get BMC mapping from omnia_core via ssh_utils."""
    return get_bmc_mapping()


def collect_system_info(bmc_ip: str) -> dict[str, Any]:
    """Collect system info from Redfish Systems endpoint."""
    data = redfish_get(bmc_ip, "/redfish/v1/Systems/System.Embedded.1")
    if not data:
        return {"error": "unreachable"}

    result = {
        "manufacturer": data.get("Manufacturer", ""),
        "model": data.get("Model", ""),
        "serial_number": data.get("SerialNumber", ""),
        "bios_version": data.get("BiosVersion", ""),
        "power_state": data.get("PowerState", ""),
        "system_health": data.get("Status", {}).get("Health", ""),
        "system_health_rollup": data.get("Status", {}).get("HealthRollup", ""),
        "hostname_reported": data.get("HostName", ""),
    }

    # CPU summary
    cpu = data.get("ProcessorSummary", {})
    result["cpu_model"] = cpu.get("Model", "")
    result["cpu_count"] = cpu.get("Count", 0)
    result["cpu_cores"] = cpu.get("CoreCount", 0)
    result["cpu_threads"] = cpu.get("LogicalProcessorCount", 0)
    result["cpu_health"] = cpu.get("Status", {}).get("Health", "")

    # Memory summary
    mem = data.get("MemorySummary", {})
    result["memory_gib"] = mem.get("TotalSystemMemoryGiB", 0)
    result["memory_health"] = mem.get("Status", {}).get("Health", "")

    return result


def collect_idrac_info(bmc_ip: str) -> dict[str, Any]:
    """Collect iDRAC manager info from Redfish."""
    data = redfish_get(bmc_ip, "/redfish/v1/Managers/iDRAC.Embedded.1")
    if not data:
        return {"error": "unreachable"}

    return {
        "idrac_firmware": data.get("FirmwareVersion", ""),
        "idrac_model": data.get("Model", ""),
        "idrac_health": data.get("Status", {}).get("Health", ""),
        "idrac_datetime": data.get("DateTime", ""),
    }


def collect_firmware_inventory(bmc_ip: str) -> list[dict[str, Any]]:
    """Collect firmware inventory from Redfish UpdateService."""
    data = redfish_get(bmc_ip, "/redfish/v1/UpdateService/FirmwareInventory")
    if not data:
        return []

    members = data.get("Members", [])
    firmware_list = []

    # Only fetch "Installed-" entries to avoid duplicates
    installed_ids = []
    for m in members:
        oid = m.get("@odata.id", "")
        fw_id = oid.split("/")[-1]
        if fw_id.startswith("Installed-") or fw_id.startswith("Current-"):
            installed_ids.append((oid, fw_id))

    # Deduplicate: prefer Installed over Current for same component
    seen_components = {}
    for oid, fw_id in installed_ids:
        # Extract component name after version: e.g. "Installed-159-2.8.2__BIOS.Setup.1-1"
        parts = fw_id.split("__", 1)
        component = parts[1] if len(parts) > 1 else fw_id
        prefix = fw_id.split("-")[0]  # Installed or Current
        if component not in seen_components or prefix == "Installed":
            seen_components[component] = oid

    for component, oid in seen_components.items():
        fw_data = redfish_get(bmc_ip, oid)
        if not fw_data:
            continue

        name = fw_data.get("Name", "")
        version = fw_data.get("Version", "")
        updateable = fw_data.get("Updateable", False)
        health = fw_data.get("Status", {}).get("Health", "")
        release_date = fw_data.get("ReleaseDate", "")
        software_id = fw_data.get("SoftwareId", "")
        fw_id_full = fw_data.get("Id", "")

        # Categorize
        category = "Other"
        for pattern, cat in KEY_FIRMWARE_PATTERNS:
            if pattern in component or pattern in name:
                category = cat
                break

        firmware_list.append({
            "component": component,
            "name": name,
            "version": version,
            "category": category,
            "updateable": updateable,
            "health": health,
            "release_date": release_date,
            "software_id": software_id,
            "id": fw_id_full,
        })

    # Sort by category, then component
    firmware_list.sort(key=lambda x: (x["category"], x["component"]))
    return firmware_list


def collect_node_inventory(node_info: dict[str, str]) -> dict[str, Any]:
    """Collect full inventory for a single node."""
    hostname = node_info["hostname"]
    bmc_ip = node_info["bmc_ip"]
    logger.info("[%s] Querying iDRAC at %s...", hostname, bmc_ip)

    start = time.time()

    system = collect_system_info(bmc_ip)
    if system.get("error"):
        elapsed = round(time.time() - start, 1)
        logger.error("[%s] FAILED (%.1fs): %s", hostname, elapsed, system['error'])
        return {
            **node_info,
            "status": "unreachable",
            "system": {},
            "idrac": {},
            "firmware": [],
            "collect_time_sec": elapsed,
        }

    idrac = collect_idrac_info(bmc_ip)
    firmware = collect_firmware_inventory(bmc_ip)

    elapsed = round(time.time() - start, 1)
    logger.info("[%s] OK — BIOS=%s iDRAC=%s firmware_items=%d (%.1fs)",
                hostname, system.get('bios_version'),
                idrac.get('idrac_firmware'), len(firmware), elapsed)

    return {
        **node_info,
        "status": "ok",
        "system": system,
        "idrac": idrac,
        "firmware": firmware,
        "collect_time_sec": elapsed,
    }


def collect_all(slurm_only: bool = False, max_workers: int = 6) -> dict[str, Any]:
    """Collect BMC inventory from all nodes. Returns structured dict."""
    logger.info("Fetching node mapping from omnia_core...")
    all_nodes = fetch_bmc_mapping()
    logger.info("Found %d nodes in PXE mapping", len(all_nodes))

    if slurm_only:
        all_nodes = [n for n in all_nodes
                     if n["functional_group"].startswith("slurm_")]
        logger.info("Filtered to %d SLURM nodes", len(all_nodes))

    results = []
    # Use thread pool for parallel collection
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(collect_node_inventory, n): n for n in all_nodes}
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as e:
                node = futures[future]
                logger.error("[%s] Exception: %s", node['hostname'], e)
                results.append({**node, "status": "error", "system": {}, "idrac": {}, "firmware": []})

    results.sort(key=lambda x: x["hostname"])

    # Build summary stats
    ok_count = sum(1 for r in results if r["status"] == "ok")
    bios_versions = set()
    idrac_versions = set()
    health_issues = []
    for r in results:
        if r["status"] != "ok":
            health_issues.append({"node": r["hostname"], "issue": "BMC unreachable"})
            continue
        bios_versions.add(r["system"].get("bios_version", ""))
        idrac_versions.add(r["idrac"].get("idrac_firmware", ""))
        sys_health = r["system"].get("system_health_rollup", "OK")
        if sys_health != "OK":
            health_issues.append({"node": r["hostname"], "issue": f"System health: {sys_health}"})
        for fw in r.get("firmware", []):
            if fw.get("health") and fw["health"] != "OK":
                health_issues.append({
                    "node": r["hostname"],
                    "issue": f"{fw['category']} {fw['name']}: health={fw['health']}"
                })

    inventory = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_nodes": len(results),
        "reachable_nodes": ok_count,
        "unreachable_nodes": len(results) - ok_count,
        "unique_bios_versions": sorted(bios_versions),
        "unique_idrac_versions": sorted(idrac_versions),
        "health_issues": health_issues,
        "nodes": results,
    }

    # Save to file
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUTS_DIR / f"bmc_inventory_{ts}.json"
    json_path.write_text(json.dumps(inventory, indent=2))
    logger.info("Saved inventory -> %s", json_path)

    # Update latest symlink-style copy
    import shutil
    latest = OUTPUTS_DIR / "latest_bmc_inventory.json"
    shutil.copy2(str(json_path), str(latest))
    logger.info("Updated latest_bmc_inventory.json")

    return inventory


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Collect BMC/iDRAC inventory via Redfish")
    parser.add_argument("--slurm-only", action="store_true",
                        help="Only collect from SLURM nodes")
    parser.add_argument("--workers", type=int, default=4,
                        help="Max parallel Redfish queries")
    args = parser.parse_args()

    result = collect_all(slurm_only=args.slurm_only, max_workers=args.workers)
    logger.info("Done: %d/%d nodes reachable", result['reachable_nodes'], result['total_nodes'])
    if result["health_issues"]:
        logger.info("%d health issues found:", len(result['health_issues']))
        for h in result["health_issues"]:
            logger.info("  - %s: %s", h['node'], h['issue'])
