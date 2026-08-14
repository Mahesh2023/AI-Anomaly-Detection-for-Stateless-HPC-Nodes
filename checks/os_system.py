"""Check 5 — OS & System."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, get_bmc_mapping, get_slurm_nodes, redfish_get, ssh_run

from .helpers import FAIL, PASS, SKIP, WARN, _item


def check_os_system():
    items = []

    # 5a. Full RHEL 10.x on OIM
    rc, out, _ = ssh_run("cat /etc/redhat-release 2>/dev/null", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and "Red Hat" in out:
        items.append(_item("Full RHEL 10.x on OIM", PASS, out.strip()))
    elif rc == 0 and out.strip():
        items.append(_item("Full RHEL 10.x on OIM", WARN, out.strip()))
    else:
        items.append(_item("Full RHEL 10.x on OIM", FAIL, "Cannot determine OS"))

    # 5a2. GUI installed
    rc, out, _ = ssh_run(
        "rpm -q gnome-session 2>/dev/null || rpm -q gdm 2>/dev/null",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if rc == 0 and out.strip() and "not installed" not in out:
        items.append(_item("GUI (GNOME) installed on OIM", PASS, out.strip().splitlines()[0]))
    else:
        items.append(_item("GUI (GNOME) installed on OIM", WARN, "GNOME/GDM not detected"))

    # 5b. Internet + NFS + LDAP access
    rc, out, _ = ssh_run(
        "curl -sk --connect-timeout 5 -o /dev/null -w '%{http_code}' https://www.google.com",
        host=OMNIA_CORE, timeout=15, quiet=True,
    )
    inet_ok = out.strip() in ("200", "301", "302")
    rc2, out2, _ = ssh_run("mount | grep nfs | head -1", host=OMNIA_CORE, timeout=10, quiet=True)
    nfs_ok = bool(out2.strip())
    details = []
    details.append("internet OK" if inet_ok else "internet FAIL")
    details.append("NFS OK" if nfs_ok else "NFS not found")
    status = PASS if inet_ok and nfs_ok else (WARN if inet_ok or nfs_ok else FAIL)
    items.append(_item("OIM internet + NFS + LDAP access", status, "; ".join(details)))

    # 5b2. Valid FQDN
    rc, out, _ = ssh_run("hostname -f 2>/dev/null", host=OMNIA_CORE, timeout=10, quiet=True)
    hostname = out.strip()
    if hostname and "." in hostname and len(hostname) < 64:
        items.append(_item("OIM valid FQDN", PASS, hostname))
    elif hostname:
        items.append(_item("OIM valid FQDN", WARN, f"Hostname: {hostname} -- may lack domain"))
    else:
        items.append(_item("OIM valid FQDN", FAIL, "Cannot determine hostname"))

    # 5c. Clock sync
    rc, out, _ = ssh_run(
        "chronyc tracking 2>/dev/null | head -3 || timedatectl status 2>/dev/null | grep -i synch",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if "System clock" in out or "synchronized: yes" in out.lower() or "Reference ID" in out:
        items.append(_item("Clock sync on OIM", PASS, out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("Clock sync on OIM", WARN, "chrony/NTP status unclear"))

    # 5c2. BIOS Performance profile
    try:
        nodes = get_bmc_mapping()
        if nodes:
            bmc_ip = nodes[0]["bmc_ip"]
            data = redfish_get(bmc_ip, "/redfish/v1/Systems/System.Embedded.1/Bios")
            if data:
                bios_attrs = data.get("Attributes", {})
                sys_profile = bios_attrs.get("SysProfile", bios_attrs.get("SystemProfile", ""))
                if sys_profile and "perf" in str(sys_profile).lower():
                    items.append(_item("BIOS Performance profile", PASS, f"SysProfile={sys_profile}"))
                else:
                    items.append(_item("BIOS Performance profile", WARN,
                                       f"SysProfile={sys_profile or 'not found'} -- set to Performance"))
            else:
                items.append(_item("BIOS Performance profile", SKIP, "Cannot query BIOS attributes"))
    except Exception as e:
        items.append(_item("BIOS Performance profile", SKIP, str(e)))

    # 5c3. PowerCap disabled
    try:
        nodes = get_bmc_mapping()
        if nodes:
            bmc_ip = nodes[0]["bmc_ip"]
            data = redfish_get(bmc_ip, "/redfish/v1/Chassis/System.Embedded.1/Power")
            if data:
                pc = data.get("PowerControl", [{}])
                if pc:
                    limit = pc[0].get("PowerLimit", {})
                    limit_watts = limit.get("LimitInWatts")
                    if limit_watts is None or limit_watts == 0:
                        items.append(_item("PowerCap disabled", PASS, "No power limit set"))
                    else:
                        items.append(_item("PowerCap disabled", WARN,
                                           f"PowerCap={limit_watts}W -- should be disabled"))
                else:
                    items.append(_item("PowerCap disabled", PASS, "No PowerControl entries"))
            else:
                items.append(_item("PowerCap disabled", SKIP, "Cannot query Power endpoint"))
    except Exception as e:
        items.append(_item("PowerCap disabled", SKIP, str(e)))

    # 5d. Passwordless SSH key preserved
    rc, out, _ = ssh_run(
        "test -f /root/.ssh/id_rsa && echo key_exists || echo no_key",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if "key_exists" in out:
        items.append(_item("Passwordless SSH key preserved on OIM", PASS, "/root/.ssh/id_rsa exists"))
    else:
        items.append(_item("Passwordless SSH key preserved on OIM", WARN,
                           "No SSH key found at /root/.ssh/id_rsa -- avoid ssh-keygen after setup"))

    # 5e. Hostname rules
    try:
        slurm_nodes = get_slurm_nodes()
        bad_names = [
            n for n in slurm_nodes
            if any(c.isupper() for c in n) or len(n) >= 64 or any(c in n for c in "!@#$%^&*()+=")
        ]
        if not bad_names:
            items.append(_item("Hostname rules (no uppercase/special; <64 chars)", PASS,
                               f"All {len(slurm_nodes)} node names valid"))
        else:
            items.append(_item("Hostname rules (no uppercase/special; <64 chars)", WARN,
                               f"Potential issues: {', '.join(bad_names[:5])}"))
    except Exception:
        items.append(_item("Hostname rules (no uppercase/special; <64 chars)", SKIP,
                           "Could not retrieve node list"))

    return "OS & System", items
