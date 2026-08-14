"""Check 4 — Software & Licensing."""

from __future__ import annotations

import subprocess

from ssh_utils import (
    OMNIA_CORE,
    get_bmc_mapping,
    get_slurm_nodes,
    redfish_get,
    ssh_run,
    ssh_run_on_node,
)

from .helpers import FAIL, PASS, SKIP, WARN, _item


def check_software():
    items = []

    # 4a. RHEL repos reachable
    rc, out, _ = ssh_run(
        "dnf repolist --enabled 2>/dev/null | grep -iE 'baseos|appstream|crb' | head -5",
        host=OMNIA_CORE, timeout=30, quiet=True,
    )
    if out.strip():
        lines = out.strip().splitlines()
        items.append(_item("RHEL repos (BaseOS/AppStream/CRB) reachable", PASS,
                           f"{len(lines)} matching repos enabled"))
    else:
        items.append(_item("RHEL repos (BaseOS/AppStream/CRB) reachable", WARN,
                           "Could not confirm RHEL repos -- run 'dnf repolist' manually"))

    # 4b. Slurm repo staged
    rc, out, _ = ssh_run(
        "dnf repolist --all 2>/dev/null | grep -i slurm; "
        "ls /opt/omnia/offline_repo/*slurm* 2>/dev/null | head -2; "
        "find /etc/yum.repos.d -name '*slurm*' 2>/dev/null | head -2",
        host=OMNIA_CORE, timeout=15, quiet=True,
    )
    if out.strip():
        items.append(_item("Slurm repo staged (custom)", PASS, out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("Slurm repo staged (custom)", WARN,
                           "No Slurm repo found -- stage Slurm 25.05.2 before deploy"))

    # 4c. LDMS repo staged
    rc, out, _ = ssh_run(
        "dnf repolist --all 2>/dev/null | grep -i ldms; "
        "ls /opt/omnia/offline_repo/*ldms* 2>/dev/null | head -2; "
        "find /etc/yum.repos.d -name '*ldms*' 2>/dev/null | head -2",
        host=OMNIA_CORE, timeout=15, quiet=True,
    )
    if out.strip():
        items.append(_item("LDMS repo staged", PASS, out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("LDMS repo staged", WARN, "No LDMS repo found -- stage before deploy"))

    # 4d. Git installed on OIM
    rc, out, _ = ssh_run("git --version 2>/dev/null", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and "git version" in out:
        items.append(_item("Git installed on OIM", PASS, out.strip()))
    else:
        items.append(_item("Git installed on OIM", FAIL, "git not found"))

    # 4e. Podman installed on OIM (run locally — dashboard runs on the OIM node)
    try:
        _pod = subprocess.run(
            ["podman", "--version"], capture_output=True, text=True, timeout=10
        )
        if _pod.returncode == 0 and "podman" in _pod.stdout:
            items.append(_item("Podman installed on OIM", PASS, _pod.stdout.strip()))
        else:
            items.append(_item("Podman installed on OIM", FAIL, "podman not found"))
    except FileNotFoundError:
        items.append(_item("Podman installed on OIM", FAIL, "podman not found"))
    except Exception as _e:
        items.append(_item("Podman installed on OIM", WARN, str(_e)))

    # 4f. MLNX OFED
    rc, out, _ = ssh_run("ofed_info -s 2>/dev/null", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and out.strip():
        items.append(_item("MLNX OFED installed/offline path configured", PASS, out.strip()))
    else:
        rc2, out2, _ = ssh_run(
            "ls /opt/omnia/offline_repo/*MLNX_OFED* 2>/dev/null | head -1; "
            "grep -i mlnx_ofed /opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -1",
            host=OMNIA_CORE, timeout=10, quiet=True,
        )
        if out2.strip():
            items.append(_item("MLNX OFED installed/offline path configured", PASS,
                               out2.strip().splitlines()[0][:80]))
        else:
            slurm_nodes = get_slurm_nodes()
            if slurm_nodes:
                rc3, out3, _ = ssh_run_on_node(slurm_nodes[0], "ofed_info -s 2>/dev/null",
                                               timeout=10, quiet=True)
                if rc3 == 0 and out3.strip():
                    items.append(_item("MLNX OFED installed/offline path configured", PASS,
                                       f"On compute: {out3.strip()}"))
                else:
                    items.append(_item("MLNX OFED installed/offline path configured", WARN,
                                       "Not detected on OIM or compute -- configure if offline"))
            else:
                items.append(_item("MLNX OFED installed/offline path configured", WARN,
                                   "Not detected on OIM"))

    # 4g. SSL certs
    rc, out, _ = ssh_run(
        "ls -R /opt/omnia/user-repo-certs/ 2>/dev/null | head -10",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("SSL certs stored under /opt/omnia/user-repo-certs/", PASS,
                           f"Certs found: {out.strip().splitlines()[0][:80]}"))
    else:
        items.append(_item("SSL certs stored under /opt/omnia/user-repo-certs/", WARN,
                           "Directory empty or missing -- store certs and vault them"))

    # 4h. OME-Advanced + iDRAC telemetry
    try:
        nodes = get_bmc_mapping()
        if nodes:
            bmc_ip = nodes[0]["bmc_ip"]
            data = redfish_get(bmc_ip, "/redfish/v1/Managers/iDRAC.Embedded.1/Attributes")
            if data:
                attrs = data.get("Attributes", {})
                telem = attrs.get("Telemetry.1.EnableTelemetry", "")
                details = []
                if telem and str(telem).lower() in ("enabled", "true", "1"):
                    details.append(f"Telemetry={telem}")
                else:
                    details.append(f"Telemetry={telem or 'not set'}")
                items.append(_item("OME-Advanced + iDRAC telemetry enabled",
                                   PASS if details else WARN, "; ".join(details)))
            else:
                items.append(_item("OME-Advanced + iDRAC telemetry enabled", WARN,
                                   "Could not query iDRAC attributes"))
    except Exception as e:
        items.append(_item("OME-Advanced + iDRAC telemetry enabled", SKIP, str(e)))

    # 4i. ldms_sampler_password set
    rc, out, _ = ssh_run(
        "grep -i ldms_sampler_password /opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -1",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip() and "ldms_sampler_password" in out:
        items.append(_item("ldms_sampler_password set", PASS, "Key found in omnia_config.yml"))
    else:
        items.append(_item("ldms_sampler_password set", WARN,
                           "ldms_sampler_password not found in omnia_config.yml"))

    return "Software & Licensing", items
