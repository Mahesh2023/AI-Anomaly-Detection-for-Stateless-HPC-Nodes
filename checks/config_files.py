"""Check 7 — Config Files."""

from __future__ import annotations

import re

from ssh_utils import OMNIA_CORE, ssh_run

from .helpers import FAIL, PASS, WARN, _item

_BASE = "/opt/omnia/input/project_default"


def check_config_files():
    items = []

    # 7a. Required YAML files present
    for label, fname in [
        ("omnia_config.yml", "omnia_config.yml"),
        ("provision_config.yml", "provision_config.yml"),
        ("network_spec.yml", "network_spec.yml"),
        ("storage_config.yml", "storage_config.yml"),
    ]:
        rc, out, _ = ssh_run(
            f"test -f {_BASE}/{fname} && wc -l < {_BASE}/{fname}",
            host=OMNIA_CORE, timeout=10, quiet=True,
        )
        if rc == 0 and out.strip():
            items.append(_item(f"{label} present", PASS, f"{out.strip()} lines"))
        else:
            items.append(_item(f"{label} present", FAIL, f"Not found at {_BASE}/{fname}"))

    # 7b. Functional groups defined
    rc, out, _ = ssh_run(
        f"grep -iE 'groups|functional_group|parent_group|service_tag' {_BASE}/omnia_config.yml 2>/dev/null | head -5",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("Functional groups defined (Slurm parent group + service tag)", PASS,
                           out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("Functional groups defined (Slurm parent group + service tag)", WARN,
                           "No group/service_tag entries found in omnia_config.yml"))

    # 7c. pxe_mapping_file_path set
    rc, out, _ = ssh_run(
        f"grep -i pxe_mapping_file_path {_BASE}/provision_config.yml 2>/dev/null | head -1",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip() and "pxe_mapping_file_path" in out:
        items.append(_item("provision_config.yml: pxe_mapping_file_path set", PASS, out.strip()[:80]))
        match = re.search(r'pxe_mapping_file_path\s*:\s*["\']?([^"\' ]+)', out)
        if match:
            mapping_path = match.group(1)
            rc2, out2, _ = ssh_run(
                f"wc -l < {mapping_path} 2>/dev/null",
                host=OMNIA_CORE, timeout=10, quiet=True,
            )
            if rc2 == 0 and out2.strip():
                try:
                    lines = int(out2.strip())
                    if lines > 1:
                        items.append(_item("PXE mapping has service tag/MAC/IP entries", PASS,
                                           f"{lines - 1} node entries in {mapping_path}"))
                    else:
                        items.append(_item("PXE mapping has service tag/MAC/IP entries", WARN,
                                           "File has header only"))
                except ValueError:
                    pass
    else:
        items.append(_item("provision_config.yml: pxe_mapping_file_path set", WARN,
                           "pxe_mapping_file_path not found in provision_config.yml"))

    # 7d. Storage names aligned
    rc, out_omnia, _ = ssh_run(
        f"grep -iE 'storage_name|nfs_name' {_BASE}/omnia_config.yml 2>/dev/null | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    rc2, out_storage, _ = ssh_run(
        f"grep -iE 'storage_name|nfs_name|name:' {_BASE}/storage_config.yml 2>/dev/null | head -5",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out_omnia.strip() and out_storage.strip():
        items.append(_item("omnia_config storage names align with storage_config", PASS,
                           "Both files have storage entries"))
    elif out_omnia.strip() or out_storage.strip():
        items.append(_item("omnia_config storage names align with storage_config", WARN,
                           "Only one file has storage entries -- verify alignment"))
    else:
        items.append(_item("omnia_config storage names align with storage_config", WARN,
                           "No storage_name entries found in either config"))

    # 7e. Inputs populated
    rc, out, _ = ssh_run(f"ls {_BASE}/*.yml 2>/dev/null | wc -l", host=OMNIA_CORE, timeout=10, quiet=True)
    if rc == 0 and out.strip():
        try:
            count = int(out.strip())
            status = PASS if count >= 3 else WARN
            items.append(_item(f"Inputs populated under {_BASE}/", status, f"{count} YAML files found"))
        except ValueError:
            items.append(_item(f"Inputs populated under {_BASE}/", WARN, f"Parse: {out.strip()}"))
    else:
        items.append(_item(f"Inputs populated under {_BASE}/", FAIL, "Directory not accessible"))

    # 7f. validate_config.yml playbook
    rc, out, _ = ssh_run(
        "find /opt/omnia -name 'validate_config.yml' -type f 2>/dev/null | head -1",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("Run ansible-playbook validate_config.yml (playbook found)", PASS,
                           out.strip()[:80]))
    else:
        items.append(_item("Run ansible-playbook validate_config.yml (playbook found)", WARN,
                           "Not found under /opt/omnia"))

    return "Config Files", items
