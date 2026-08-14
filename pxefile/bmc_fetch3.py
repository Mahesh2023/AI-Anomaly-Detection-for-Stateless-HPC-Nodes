#!/usr/bin/env python3
from __future__ import annotations

import csv
import ipaddress
import logging
from pathlib import Path
from typing import Any

import requests

from settings import BMC_INVENTORY_FILE, IDRAC_PASS, IDRAC_USER

logger = logging.getLogger(__name__)

# ── Default hardcoded list (fallback if CSV is missing) ──────────────────
_DEFAULT_BMC_LIST = [
    # (bmc_ip, profile, group)
    ("10.0.0.1", "slurm_control_node_x86_64", "grp0"),
    ("10.0.0.2", "slurm_node_x86_64", "grp1"),
    ("10.0.0.3", "slurm_node_x86_64", "grp1"),
    ("10.0.0.4", "slurm_node_x86_64", "grp1"),
    ("10.0.0.5", "service_kube_node_x86_64", "grp4"),
    ("10.0.0.6", "login_compiler_node_x86_64", "grp3"),
    ("10.0.0.7", "service_kube_node_x86_64", "grp4"),
    ("10.0.0.8", "service_kube_control_plane_x86_64", "grp5"),
    ("10.0.0.9", "service_kube_control_plane_x86_64", "grp5"),
    ("10.0.0.10", "service_kube_control_plane_x86_64", "grp5"),
    ("10.0.0.11", "slurm_node_x86_64", "grp2"),
    ("10.0.0.12", "login_node_x86_64", "grp7"),
]


def _load_bmc_list_from_csv(csv_path: str) -> list[tuple[str, str, str]]:
    """Load BMC inventory from a CSV file with columns: ip, profile, group."""
    entries: list[tuple[str, str, str]] = []
    try:
        with open(csv_path, newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                entries.append((row["ip"], row["profile"], row["group"]))
        logger.info("Loaded %d BMC entries from %s", len(entries), csv_path)
    except FileNotFoundError:
        logger.warning(
            "BMC inventory file %s not found, using hardcoded defaults", csv_path
        )
        return list(_DEFAULT_BMC_LIST)
    except Exception:
        logger.exception(
            "Failed to parse BMC inventory file %s, using hardcoded defaults", csv_path
        )
        return list(_DEFAULT_BMC_LIST)
    return entries if entries else list(_DEFAULT_BMC_LIST)


BMC_LIST = _load_bmc_list_from_csv(BMC_INVENTORY_FILE)

USERNAME = IDRAC_USER
PASSWORD = IDRAC_PASS
if not PASSWORD:
    raise RuntimeError(
        "IDRAC_PASS environment variable is not set. "
        "BMC operations require valid iDRAC credentials."
    )
USE_HTTPS = True   # set False to force HTTP if a BMC doesn’t speak HTTPS
VERIFY_TLS = False
TIMEOUT = 10
OUTPUT_FILE = Path("pxe_hosts.csv")

FIELDS = [
    "profile", "group", "asset_tag", "service_tag",
    "hostname", "primary_mac", "primary_ip",
    "bmc_mac", "bmc_ip",
]

def redfish_get(bmc_ip: str, path: str) -> dict[str, Any]:
    scheme = "https" if USE_HTTPS else "http"
    url = f"{scheme}://{bmc_ip}{path}"
    resp = requests.get(url, auth=(USERNAME, PASSWORD), verify=VERIFY_TLS, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()

def has_private_ip(nic: dict[str, Any]) -> bool:
    for addr in nic.get("IPv4Addresses") or []:
        ip = addr.get("Address")
        try:
            if ip and ipaddress.ip_address(ip).is_private:
                return True
        except ValueError:
            pass
    return False

def choose_primary_mac(nic_entries: list[dict[str, Any]]) -> str:
    link_up = [nj for nj in nic_entries if nj.get("LinkStatus") == "LinkUp" and nj.get("MACAddress")]
    private_up = [nj for nj in link_up if has_private_ip(nj)]
    if private_up:
        return private_up[0]["MACAddress"]
    if link_up:
        return link_up[0]["MACAddress"]
    for nj in nic_entries:
        mac = nj.get("MACAddress")
        if mac:
            return mac
    return ""

def fetch_bmc(bmc_ip: str, profile: str, group: str) -> dict[str, str]:
    sys_j = redfish_get(bmc_ip, "/redfish/v1/Systems/System.Embedded.1")
    hostname = sys_j.get("HostName") or sys_j.get("Name") or "System"
    service_tag = sys_j.get("SerialNumber") or sys_j.get("SKU") or ""
    asset_tag = sys_j.get("AssetTag") or ""

    nic_entries = []
    try:
        nics = redfish_get(bmc_ip, "/redfish/v1/Systems/System.Embedded.1/EthernetInterfaces")
        for m in nics.get("Members", []):
            nic_entries.append(redfish_get(bmc_ip, m["@odata.id"]))
    except (requests.RequestException, KeyError) as e:
        logger.warning("%s: NIC enumeration failed: %s", bmc_ip, e)
    primary_mac = choose_primary_mac(nic_entries)

    bmc_mac = ""
    try:
        m_nics = redfish_get(bmc_ip, "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces")
        for m in m_nics.get("Members", []):
            mj = redfish_get(bmc_ip, m["@odata.id"])
            mac = mj.get("MACAddress") or ""
            if mac:
                bmc_mac = mac
                break
    except (requests.RequestException, KeyError) as e:
        logger.warning("%s: BMC MAC lookup failed: %s", bmc_ip, e)

    return {
        "profile": profile,
        "group": group,
        "asset_tag": asset_tag,
        "service_tag": service_tag,
        "hostname": hostname,
        "primary_mac": primary_mac,
        "primary_ip": "",   # Redfish doesn’t reliably expose host data IP
        "bmc_mac": bmc_mac,
        "bmc_ip": bmc_ip,
    }

def main() -> None:
    with OUTPUT_FILE.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for bmc_ip, profile, group in BMC_LIST:
            try:
                writer.writerow(fetch_bmc(bmc_ip, profile, group))
            except (requests.RequestException, KeyError, ValueError) as e:
                logger.warning("%s: %s", bmc_ip, e)
                continue
    logger.info("Wrote %s", OUTPUT_FILE)

if __name__ == "__main__":
    main()
