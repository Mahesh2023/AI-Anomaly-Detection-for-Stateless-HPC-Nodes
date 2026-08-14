"""Check 11 — Pre-Provision Checks."""

from __future__ import annotations

import re

from ssh_utils import (
    OMNIA_CORE,
    get_bmc_mapping,
    get_slurm_nodes,
    redfish_get,
    ssh_run,
    ssh_run_parallel,
)

from .helpers import FAIL, PASS, SKIP, WARN, _item


def check_pre_provision():
    items = []

    # 11a. Time sync across nodes (<5s drift)
    try:
        slurm_nodes = get_slurm_nodes()
        if slurm_nodes:
            results = ssh_run_parallel(
                [(n, "date +%s") for n in slurm_nodes], max_workers=8, timeout=10,
            )
            times = {
                node: int(out.strip())
                for node, (rc, out, _) in results.items()
                if rc == 0 and out.strip().isdigit()
            }
            if times:
                spread = max(times.values()) - min(times.values())
                status = PASS if spread <= 5 else WARN
                items.append(_item("Time sync across nodes (<5s drift)", status,
                                   f"Max drift: {spread}s across {len(times)} nodes"))
    except Exception as e:
        items.append(_item("Time sync across nodes (<5s drift)", SKIP, str(e)))

    # 11b. PXE mapping readable + valid MACs
    try:
        nodes = get_bmc_mapping()
        items.append(_item("PXE mapping file readable", PASS, f"{len(nodes)} nodes in mapping"))
        mac_pattern = re.compile(r'^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$')
        bad_macs = [
            f"{n.get('hostname', '?')}: {n.get('mac', n.get('mac_address', ''))}"
            for n in nodes
            if (mac := n.get("mac", n.get("mac_address", ""))) and not mac_pattern.match(mac.strip())
        ]
        if not bad_macs:
            items.append(_item("PXE mapping MAC addresses valid", PASS,
                               f"All {len(nodes)} entries have valid MACs or no MAC column"))
        else:
            items.append(_item("PXE mapping MAC addresses valid", WARN,
                               f"{len(bad_macs)} invalid: {', '.join(bad_macs[:3])}"))
    except Exception as e:
        items.append(_item("PXE mapping file readable", FAIL, str(e)))

    # 11c. PXE boot active on compute nodes via Redfish
    try:
        bmc_nodes = get_bmc_mapping()
        pxe_ok, pxe_fail = 0, []
        for n in bmc_nodes[:min(3, len(bmc_nodes))]:
            d = redfish_get(n["bmc_ip"], "/redfish/v1/Systems/System.Embedded.1")
            if d:
                if "pxe" in str(d.get("Boot", {})).lower():
                    pxe_ok += 1
                else:
                    pxe_fail.append(n["hostname"])
        if pxe_ok > 0 and not pxe_fail:
            items.append(_item("PXE boot active on compute BMCs", PASS,
                               f"{pxe_ok} sampled nodes have PXE in boot config"))
        elif pxe_fail:
            items.append(_item("PXE boot active on compute BMCs", WARN,
                               f"PXE not found on: {', '.join(pxe_fail)}"))
    except Exception as e:
        items.append(_item("PXE boot active on compute BMCs", SKIP, str(e)))

    # 11d. OME CLI available
    rc, out, _ = ssh_run(
        "which omecli 2>/dev/null || which racadm 2>/dev/null",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if rc == 0 and out.strip():
        items.append(_item("OME CLI available", PASS, out.strip()))
    else:
        items.append(_item("OME CLI available", WARN, "omecli/racadm not found on OIM"))

    # 11e. OME discovery configured
    rc, out, _ = ssh_run(
        "grep -iE 'ome_ip|ome_host|discovery_profile' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("OME discovery/server import configured", PASS,
                           out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("OME discovery/server import configured", WARN,
                           "No OME discovery settings found in config"))

    # 11f. IB fabric health
    rc, out, _ = ssh_run(
        "ibstat 2>/dev/null | grep -c 'State:' || echo 0",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    try:
        ib_ports = int(out.strip())
        if ib_ports > 0:
            rc2, out2, _ = ssh_run(
                "ibstat 2>/dev/null | grep -E 'State:|Physical state:' | head -6",
                host=OMNIA_CORE, timeout=10, quiet=True,
            )
            active = out2.lower().count("active") if out2 else 0
            items.append(_item("IB fabric (SFM/UFM) health", PASS,
                               f"{ib_ports} IB port(s); {active} active link(s)"))
        else:
            items.append(_item("IB fabric (SFM/UFM) health", WARN,
                               "No IB ports on OIM -- verify SFM/UFM on dedicated host"))
    except ValueError:
        items.append(_item("IB fabric (SFM/UFM) health", SKIP, "Cannot determine"))

    # 11g. Ansible connectivity
    rc, out, _ = ssh_run(
        "ansible all -m ping --one-line 2>/dev/null | head -5",
        host=OMNIA_CORE, timeout=30, quiet=True,
    )
    if out.strip() and "SUCCESS" in out:
        items.append(_item("Ansible ping connectivity", PASS,
                           f"{out.count('SUCCESS')} host(s) responded SUCCESS"))
    elif out.strip():
        items.append(_item("Ansible ping connectivity", WARN,
                           f"Partial: {out.strip().splitlines()[0][:80]}"))
    else:
        items.append(_item("Ansible ping connectivity", WARN,
                           "ansible ping returned no output -- check inventory"))

    # 11h. Provision readiness reminder
    items.append(_item("Provision readiness", WARN,
                       "Review all checks above before running ansible-playbook provision.yml"))

    return "Pre-Provision Checks", items
