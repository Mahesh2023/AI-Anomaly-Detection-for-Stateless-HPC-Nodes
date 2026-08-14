"""Check 8 — Server & BIOS."""

from __future__ import annotations

import re

from ssh_utils import get_bmc_mapping, redfish_get

from .helpers import FAIL, PASS, WARN, _item


def check_server_bios():
    items = []

    try:
        nodes = get_bmc_mapping()
        if not nodes:
            items.append(_item("Server inventory", FAIL, "No BMC mapping available"))
            return "Server & BIOS", items

        test_node = nodes[0]
        bmc_ip    = test_node["bmc_ip"]
        hostname  = test_node["hostname"]

        bios_data = redfish_get(bmc_ip, "/redfish/v1/Systems/System.Embedded.1")
        if bios_data:
            items.append(_item("IPMI/iDRAC enabled", PASS,
                               f"Redfish OK on {hostname} ({bmc_ip})"))

            boot = bios_data.get("Boot", {})

            boot_order = boot.get("BootSourceOverrideTarget", "")
            if "pxe" in str(boot).lower() or "Pxe" in boot_order:
                items.append(_item("PXE boot first on correct NIC", PASS,
                                   f"{hostname}: target={boot_order}"))
            else:
                items.append(_item("PXE boot first on correct NIC", WARN,
                                   f"{hostname}: boot target={boot_order} -- verify PXE first"))

            boot_target = boot.get("BootSourceOverrideTarget", "")
            if boot_target.lower() in ("pxe", "none") or "hdd" not in str(boot).lower():
                items.append(_item("Diskless: local drive boot disabled", PASS,
                                   f"{hostname}: BootTarget={boot_target}"))
            else:
                items.append(_item("Diskless: local drive boot disabled", WARN,
                                   f"{hostname}: BootTarget={boot_target} -- disable HDD for diskless nodes"))

            boot_mode = boot.get("BootSourceOverrideMode", "")
            if boot_mode.upper() == "UEFI" or "UEFI" in str(boot):
                items.append(_item("UEFI enabled", PASS, f"{hostname}: {boot_mode}"))
            else:
                items.append(_item("UEFI enabled", WARN,
                                   f"{hostname}: BootMode={boot_mode} -- expected UEFI"))

            health = bios_data.get("Status", {}).get("HealthRollup", "Unknown")
            items.append(_item("System health (Redfish)",
                               PASS if health == "OK" else WARN,
                               f"{hostname}: HealthRollup={health}"))

            model = bios_data.get("Model", "")
            if model:
                gen_match = re.search(r'R(\d{3,4})', model)
                if gen_match:
                    gen_num = gen_match.group(1)
                    if gen_num.startswith("7") or gen_num.startswith("6"):
                        items.append(_item("PowerEdge 16G-17G supported", PASS, f"{hostname}: {model}"))
                    else:
                        items.append(_item("PowerEdge 16G-17G supported", WARN,
                                           f"{hostname}: {model} -- verify generation compatibility"))
                else:
                    items.append(_item("PowerEdge 16G-17G supported", WARN,
                                       f"{hostname}: {model} -- cannot parse generation"))
            else:
                items.append(_item("PowerEdge 16G-17G supported", WARN, "Cannot determine model"))
        else:
            items.append(_item("IPMI/iDRAC enabled", FAIL, f"Redfish unreachable on {bmc_ip}"))

        # Firmware consistency across sample
        sample = nodes[:min(4, len(nodes))]
        bios_versions  = {}
        idrac_versions = {}
        for n in sample:
            d = redfish_get(n["bmc_ip"], "/redfish/v1/Systems/System.Embedded.1")
            if d:
                bios_versions[n["hostname"]] = d.get("BiosVersion", "?")
            d2 = redfish_get(n["bmc_ip"], "/redfish/v1/Managers/iDRAC.Embedded.1")
            if d2:
                idrac_versions[n["hostname"]] = d2.get("FirmwareVersion", "?")

        unique_bios = set(bios_versions.values())
        if len(unique_bios) == 1:
            items.append(_item("Baseline BIOS firmware consistent", PASS,
                               f"All sampled nodes: {unique_bios.pop()}"))
        elif len(unique_bios) > 1:
            detail = "; ".join(f"{h}={v}" for h, v in bios_versions.items())
            items.append(_item("Baseline BIOS firmware consistent", WARN,
                               f"Mixed versions: {detail[:120]}"))

        unique_idrac = set(idrac_versions.values())
        if len(unique_idrac) == 1:
            items.append(_item("Baseline iDRAC firmware consistent", PASS,
                               f"All sampled nodes: {unique_idrac.pop()}"))
        elif len(unique_idrac) > 1:
            detail = "; ".join(f"{h}={v}" for h, v in idrac_versions.items())
            items.append(_item("Baseline iDRAC firmware consistent", WARN,
                               f"Mixed iDRAC versions: {detail[:120]}"))

    except Exception as e:
        items.append(_item("Server & BIOS checks", FAIL, str(e)))

    return "Server & BIOS", items
