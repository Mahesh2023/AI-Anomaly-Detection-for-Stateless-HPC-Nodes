"""Check 10 — Ports & Hardware."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, get_slurm_nodes, ssh_run, ssh_run_on_node

from .helpers import PASS, SKIP, WARN, _item

_CRITICAL_PORTS = [
    (22,   "SSH"),   (67,   "DHCP"),   (69,   "TFTP"),  (80,   "HTTP"),
    (443,  "HTTPS"), (623,  "IPMI/Redfish"), (2222, "Omnia SSH"),
    (2225, "Omnia SCP"), (5000, "Container Registry"),
    (5432, "PostgreSQL"), (6443, "K8s API"), (8080, "HTTP Alt"),
    (8443, "HTTPS Alt"), (9000, "Minio/Monitoring"),
    (111,  "NFS portmap"), (2049, "NFS"),
]


def check_ports_hardware():
    items = []

    # 10a. Required ports on OIM
    rc, out, _ = ssh_run("ss -tlnp | grep LISTEN", host=OMNIA_CORE, timeout=10, quiet=True)
    listening = out if rc == 0 else ""

    open_count = 0
    for port, svc in _CRITICAL_PORTS:
        found = any(f":{port}" in seg for seg in listening.split())
        if found:
            open_count += 1
            items.append(_item(f"Port {port} ({svc}) listening", PASS, "Port open on OIM"))
        else:
            items.append(_item(f"Port {port} ({svc}) listening", WARN,
                               f"Port {port} not detected -- may be expected pre-install"))

    items.append(_item("Ports summary",
                       PASS if open_count >= 5 else WARN,
                       f"{open_count}/{len(_CRITICAL_PORTS)} required ports open"))

    # 10b. BOSS/NVMe on OIM
    rc, out, _ = ssh_run(
        "lsblk -d -o NAME,MODEL,SIZE,TYPE | grep -iE 'boss|nvme' | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("BOSS/NVMe card on OIM", PASS, out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("BOSS/NVMe card on OIM", WARN, "No BOSS/NVMe detected via lsblk"))

    # 10c. GPU on compute nodes
    try:
        slurm_nodes = get_slurm_nodes()
        if slurm_nodes:
            rc, out, _ = ssh_run_on_node(
                slurm_nodes[0],
                r"lspci | grep -i 'nvidia\|gpu\|3d controller' | head -3",
                timeout=15, quiet=True,
            )
            if out.strip():
                items.append(_item("GPU detected on compute nodes", PASS,
                                   out.strip().splitlines()[0][:80]))
            else:
                items.append(_item("GPU detected on compute nodes", WARN,
                                   "No GPU detected on first compute node"))
    except Exception:
        items.append(_item("GPU detected on compute nodes", SKIP, "Cannot check compute nodes"))

    # 10d. IB HCA on compute nodes
    try:
        slurm_nodes = get_slurm_nodes()
        if slurm_nodes:
            rc, out, _ = ssh_run_on_node(
                slurm_nodes[0],
                "ibstat 2>/dev/null | grep -E 'CA |Port ' | head -4; "
                "lspci | grep -i mellanox | head -2",
                timeout=15, quiet=True,
            )
            if out.strip():
                items.append(_item("IB HCA on compute nodes", PASS,
                                   out.strip().splitlines()[0][:80]))
            else:
                items.append(_item("IB HCA on compute nodes", WARN,
                                   "No IB HCA detected on first compute node"))
    except Exception:
        items.append(_item("IB HCA on compute nodes", SKIP, "Cannot check compute nodes"))

    # 10e. Root disk >= 50GB on OIM
    rc, out, _ = ssh_run("df -BG / | awk 'NR==2{print $2}'", host=OMNIA_CORE, timeout=10, quiet=True)
    if out.strip():
        try:
            size_gb = int(out.strip().replace("G", ""))
            if size_gb >= 50:
                items.append(_item("OIM root disk >= 50GB", PASS, f"{size_gb}GB"))
            else:
                items.append(_item("OIM root disk >= 50GB", WARN, f"Only {size_gb}GB"))
        except ValueError:
            items.append(_item("OIM root disk >= 50GB", WARN, f"Cannot parse: {out.strip()}"))
    else:
        items.append(_item("OIM root disk >= 50GB", SKIP, "Cannot determine"))

    return "Ports & Hardware", items
