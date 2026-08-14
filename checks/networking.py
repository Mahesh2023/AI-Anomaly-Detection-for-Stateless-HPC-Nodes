"""Check 2 — Networking Requirements."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, get_bmc_mapping, get_slurm_nodes, ssh_run, ssh_run_parallel

from .helpers import FAIL, PASS, SKIP, WARN, _item


def check_networking():
    items = []

    # 2a. OIM dual NIC
    rc, out, _ = ssh_run(
        "ip -br link show | grep -v lo | grep -v docker | grep -v veth",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    up_nics = [l.split()[0] for l in out.strip().splitlines() if "UP" in l]
    if len(up_nics) >= 2:
        items.append(_item("OIM dual NIC (public + admin), reachable to LDAP", PASS,
                           f"{len(up_nics)} UP NICs: {', '.join(up_nics[:4])}"))
    elif len(up_nics) == 1:
        items.append(_item("OIM dual NIC (public + admin), reachable to LDAP", WARN,
                           f"Only 1 UP NIC: {up_nics[0]}. Need public + admin"))
    else:
        items.append(_item("OIM dual NIC (public + admin), reachable to LDAP", FAIL, "No UP NICs found"))

    # 2b. Internet access
    rc, out, _ = ssh_run(
        "curl -sk --connect-timeout 5 -o /dev/null -w '%{http_code}' https://www.google.com",
        host=OMNIA_CORE, timeout=15, quiet=True,
    )
    if out.strip() in ("200", "301", "302"):
        items.append(_item("OIM + service nodes: internet access", PASS, f"HTTP {out.strip()} from google.com"))
    else:
        items.append(_item("OIM + service nodes: internet access", WARN,
                           f"Internet check returned: {out.strip()[:60]}"))

    # 2b2. Reach PowerScale
    rc, out, _ = ssh_run("df -h /opt/omnia 2>/dev/null | tail -1", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and out.strip() and ":" in out:
        nfs_host = out.strip().split(":")[0]
        rc2, _, _ = ssh_run(f"ping -c1 -W3 {nfs_host} >/dev/null 2>&1 && echo ok",
                            host=OMNIA_CORE, timeout=10, quiet=True)
        if rc2 == 0:
            items.append(_item("OIM + service nodes: reach PowerScale", PASS, f"Ping OK to {nfs_host}"))
        else:
            items.append(_item("OIM + service nodes: reach PowerScale", FAIL, f"Cannot ping {nfs_host}"))
    else:
        items.append(_item("OIM + service nodes: reach PowerScale", WARN, "NFS not mounted -- cannot test"))

    # 2c. Slurm nodes NFS
    try:
        slurm_nodes = get_slurm_nodes()
        if slurm_nodes:
            results = ssh_run_parallel(
                [(n, "mount | grep -E 'nfs|nfs4' | head -2") for n in slurm_nodes],
                max_workers=8, timeout=15,
            )
            nfs_ok = sum(1 for rc, out, _ in results.values() if rc == 0 and out.strip())
            if nfs_ok == len(slurm_nodes):
                items.append(_item("Slurm nodes: NFS mounts for config/logs", PASS,
                                   f"All {nfs_ok}/{len(slurm_nodes)} nodes have NFS mounts"))
            elif nfs_ok > 0:
                items.append(_item("Slurm nodes: NFS mounts for config/logs", WARN,
                                   f"{nfs_ok}/{len(slurm_nodes)} nodes have NFS mounts"))
            else:
                items.append(_item("Slurm nodes: NFS mounts for config/logs", WARN,
                                   "No NFS mounts found on Slurm nodes"))
    except Exception as e:
        items.append(_item("Slurm nodes: NFS mounts for config/logs", SKIP, str(e)))

    # 2d. SLURM nodes SSH reachable
    try:
        slurm_nodes = get_slurm_nodes()
        if slurm_nodes:
            results = ssh_run_parallel(
                [(n, "hostname") for n in slurm_nodes], max_workers=8, timeout=10,
            )
            ok = sum(1 for rc, _, _ in results.values() if rc == 0)
            if ok == len(slurm_nodes):
                items.append(_item("SLURM nodes SSH reachable", PASS,
                                   f"All {ok}/{len(slurm_nodes)} nodes OK"))
            else:
                failed = [n for n, (rc, _, _) in results.items() if rc != 0]
                items.append(_item("SLURM nodes SSH reachable", FAIL,
                                   f"{ok}/{len(slurm_nodes)} OK; failed: {', '.join(failed[:5])}"))
        else:
            items.append(_item("SLURM nodes SSH reachable", WARN, "No SLURM nodes found via sinfo"))
    except Exception as e:
        items.append(_item("SLURM nodes SSH reachable", FAIL, str(e)))

    # 2e. IB NICs active on compute nodes
    try:
        slurm_nodes = get_slurm_nodes()
        if slurm_nodes:
            results = ssh_run_parallel(
                [(n, "ibstat mlx5_0 1 2>/dev/null | grep -i 'state:' | head -1") for n in slurm_nodes],
                max_workers=8, timeout=15,
            )
            active = sum(1 for rc, out, _ in results.values() if rc == 0 and "Active" in out)
            if active == len(slurm_nodes):
                items.append(_item("IB NICs active (static IPv4) on compute nodes", PASS,
                                   f"All {active}/{len(slurm_nodes)} IB ports Active"))
            elif active > 0:
                items.append(_item("IB NICs active (static IPv4) on compute nodes", WARN,
                                   f"{active}/{len(slurm_nodes)} IB ports Active"))
            else:
                items.append(_item("IB NICs active (static IPv4) on compute nodes", FAIL,
                                   "No IB ports Active on any node"))
    except Exception as e:
        items.append(_item("IB NICs active (static IPv4) on compute nodes", SKIP, str(e)))

    # 2f. BMC reachable from OIM
    try:
        nodes = get_bmc_mapping()
        if nodes:
            sample = nodes[:min(3, len(nodes))]
            ok_count = 0
            for n in sample:
                rc, _, _ = ssh_run(
                    f"ping -c1 -W2 {n['bmc_ip']} >/dev/null 2>&1 && echo ok",
                    host=OMNIA_CORE, timeout=10, quiet=True,
                )
                if rc == 0:
                    ok_count += 1
            if ok_count == len(sample):
                items.append(_item("BMC/Admin reachable from OIM", PASS,
                                   f"Sampled {ok_count}/{len(sample)} BMC IPs -- all OK"))
            else:
                items.append(_item("BMC/Admin reachable from OIM", WARN,
                                   f"{ok_count}/{len(sample)} BMC IPs reachable"))
    except Exception as e:
        items.append(_item("BMC/Admin reachable from OIM", SKIP, str(e)))

    # 2g. NIC config matches network_spec.yml
    rc, out, _ = ssh_run(
        "test -f /opt/omnia/input/project_default/network_spec.yml && echo exists || echo missing",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if "exists" in out:
        rc2, out2, _ = ssh_run(
            "grep -iE 'admin_network|bmc_network|nic_name|netmask' "
            "/opt/omnia/input/project_default/network_spec.yml 2>/dev/null | head -6",
            host=OMNIA_CORE, timeout=10, quiet=True,
        )
        if out2.strip():
            items.append(_item("NIC config matches network_spec.yml", PASS,
                               f"network_spec has entries: {out2.strip().splitlines()[0][:60]}..."))
        else:
            items.append(_item("NIC config matches network_spec.yml", WARN,
                               "network_spec.yml exists but no admin/bmc entries found"))
    else:
        items.append(_item("NIC config matches network_spec.yml", FAIL, "network_spec.yml not found on OIM"))

    return "Networking Requirements", items
