"""Check 1 — Infrastructure Setup."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, get_bmc_mapping, redfish_get, ssh_run

from .helpers import FAIL, PASS, SKIP, WARN, _item


def check_infrastructure():
    items = []

    # 1a. iDRAC IPs reachable
    try:
        nodes = get_bmc_mapping()
        reachable, unreachable = 0, []
        for n in nodes:
            rc, _, _ = ssh_run(
                f"ping -c1 -W2 {n['bmc_ip']} >/dev/null 2>&1 && echo ok",
                host=OMNIA_CORE, timeout=10, quiet=True,
            )
            if rc == 0:
                reachable += 1
            else:
                unreachable.append(n["hostname"])
        if not unreachable:
            items.append(_item("iDRAC IPs reachable (static IPs set)", PASS,
                               f"All {reachable} BMC IPs respond to ping"))
        else:
            items.append(_item("iDRAC IPs reachable (static IPs set)", FAIL,
                               f"{len(unreachable)} unreachable: {', '.join(unreachable[:5])}"))
    except Exception as e:
        items.append(_item("iDRAC IPs reachable (static IPs set)", FAIL, str(e)))

    # 1b. Common iDRAC credentials work
    try:
        nodes = get_bmc_mapping()
        if nodes:
            test_ip = nodes[0]["bmc_ip"]
            data = redfish_get(test_ip, "/redfish/v1/Systems/System.Embedded.1")
            if data and data.get("Id"):
                items.append(_item("Common iDRAC credentials (root/calvin)", PASS,
                                   f"Redfish auth OK on {test_ip}"))
            else:
                items.append(_item("Common iDRAC credentials (root/calvin)", FAIL,
                                   f"Redfish auth failed on {test_ip}"))
    except Exception as e:
        items.append(_item("Common iDRAC credentials (root/calvin)", FAIL, str(e)))

    # 1c. VLANs wired
    rc, out, _ = ssh_run(
        "ip -br link show | grep -v lo | grep -v docker | grep -v veth",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    nics = out.strip().splitlines() if out.strip() else []
    vlan_nics = [l for l in nics if "." in l.split()[0] or "vlan" in l.split()[0].lower()]
    if vlan_nics:
        items.append(_item("VLANs wired (Public/iDRAC/PXE/Admin/IB)", PASS,
                           f"{len(vlan_nics)} VLAN interfaces found"))
    else:
        items.append(_item("VLANs wired (Public/iDRAC/PXE/Admin/IB)", WARN,
                           "No VLAN sub-interfaces detected -- verify trunk/access config on switch"))

    # 1d. SFM/UFM deployed for IB
    rc, out, _ = ssh_run(
        "systemctl is-active ufmd 2>/dev/null || systemctl is-active opensm 2>/dev/null || "
        "docker ps --format '{{.Names}}' 2>/dev/null | grep -iE 'ufm|sfm' | head -1 || "
        "podman ps --format '{{.Names}}' 2>/dev/null | grep -iE 'ufm|sfm' | head -1",
        host=OMNIA_CORE, timeout=15, quiet=True,
    )
    if out.strip() and ("active" in out or out.strip()):
        items.append(_item("SFM/UFM deployed for IB", PASS, out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("SFM/UFM deployed for IB", WARN,
                           "UFM/SFM/OpenSM not detected on OIM -- may be on dedicated host"))

    # 1e. OME deployed
    rc, out, _ = ssh_run(
        "ss -tlnp | grep -E ':443 |:2607 ' | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("OME deployed / management services", PASS, out.strip()[:120]))
    else:
        items.append(_item("OME deployed / management services", WARN,
                           "No OME ports detected on OIM -- verify OME is on a separate host"))

    # 1f. PowerScale NFS + SmartConnect
    rc, out, _ = ssh_run("df -h /opt/omnia 2>/dev/null | tail -1", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and out.strip() and ":" in out:
        nfs_server = out.strip().split(":")[0]
        items.append(_item("PowerScale NFS mounted on /opt/omnia", PASS,
                           f"NFS from {nfs_server}"))
        rc2, out2, _ = ssh_run(f"host {nfs_server} 2>&1 | head -2",
                               host=OMNIA_CORE, timeout=10, quiet=True)
        if rc2 == 0 and ("has address" in out2 or "domain name pointer" in out2):
            items.append(_item("SmartConnect DNS resolves", PASS, out2.strip()[:80]))
        else:
            items.append(_item("SmartConnect DNS resolves", WARN,
                               f"DNS for {nfs_server}: {out2.strip()[:60]}"))
    else:
        rc2, out2, _ = ssh_run("mount | grep /opt/omnia", host=OMNIA_CORE, timeout=10, quiet=True)
        if out2.strip():
            items.append(_item("PowerScale NFS mounted on /opt/omnia", PASS, out2.strip()[:120]))
        else:
            items.append(_item("PowerScale NFS mounted on /opt/omnia", FAIL,
                               "No NFS mount found on /opt/omnia"))
        items.append(_item("SmartConnect DNS resolves", SKIP, "NFS not mounted"))

    # 1g. DNS resolution
    rc, out, _ = ssh_run("host google.com 2>&1 | head -1", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and "has address" in out:
        items.append(_item("DNS resolution from OIM", PASS, out.strip()[:80]))
    else:
        items.append(_item("DNS resolution from OIM", WARN, f"DNS lookup failed: {out[:80]}"))

    # 1h. LDAP reachable
    rc, out, _ = ssh_run(
        "grep -i ldap_server_ip /opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | "
        "awk -F: '{print $2}' | tr -d ' \"\\'' | head -1",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    ldap_ip = out.strip()
    if ldap_ip:
        rc2, _, _ = ssh_run(f"ping -c1 -W3 {ldap_ip} >/dev/null 2>&1 && echo ok",
                            host=OMNIA_CORE, timeout=10, quiet=True)
        if rc2 == 0:
            items.append(_item("LDAP server reachable", PASS, f"Ping OK to {ldap_ip}"))
        else:
            items.append(_item("LDAP server reachable", FAIL, f"Cannot ping {ldap_ip}"))
    else:
        items.append(_item("LDAP server reachable", WARN,
                           "ldap_server_ip not found in omnia_config.yml"))

    # 1i. DHCP service
    rc, out, _ = ssh_run("ss -ulnp | grep ':67 ' | head -1", host=OMNIA_CORE, timeout=10, quiet=True)
    if out.strip():
        items.append(_item("DHCP service on OIM", PASS, out.strip()[:80]))
    else:
        items.append(_item("DHCP service on OIM", WARN,
                           "No DHCP on port 67 -- verify external DHCP configured"))

    return "Infrastructure Setup", items
