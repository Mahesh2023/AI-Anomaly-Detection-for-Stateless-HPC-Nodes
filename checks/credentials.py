"""Check 6 — Credentials & Security."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, SLURM_CONTROLLER, get_bmc_mapping, redfish_get, ssh_run

from .helpers import FAIL, PASS, WARN, _item


def check_credentials():
    items = []

    # 6a. Common BMC creds across nodes
    try:
        nodes = get_bmc_mapping()
        sample = nodes[:min(3, len(nodes))]
        ok, fail_nodes = 0, []
        for n in sample:
            data = redfish_get(n["bmc_ip"], "/redfish/v1/Systems/System.Embedded.1")
            if data and data.get("Id"):
                ok += 1
            else:
                fail_nodes.append(n["hostname"])
        if ok == len(sample):
            items.append(_item("Common BMC creds across nodes", PASS,
                               f"Tested {ok}/{len(sample)} nodes -- all OK"))
        else:
            items.append(_item("Common BMC creds across nodes", FAIL,
                               f"Auth failed on: {', '.join(fail_nodes)}"))
    except Exception as e:
        items.append(_item("Common BMC creds across nodes", FAIL, str(e)))

    # 6b. provision_password set
    rc, out, _ = ssh_run(
        "grep -i provision_password /opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -1",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip() and "provision_password" in out:
        items.append(_item("provision_password set", PASS, "Key found in omnia_config.yml"))
    else:
        items.append(_item("provision_password set", WARN, "Key not found -- set before deploy"))

    # 6c. Vault service creds
    vault_keys = [
        "db_password", "pulp_password", "dockerhub_password", "slurm_db_password",
        "ldap_bind_password", "minio_password", "csi_password", "ldms_sampler_password",
    ]
    rc, out, _ = ssh_run(
        "grep -iE '" + "|".join(vault_keys) + "' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    found_keys = [k for k in vault_keys if k.lower() in out.lower()]
    if len(found_keys) >= 4:
        items.append(_item("Vault service creds (DB/Pulp/DockerHub/Slurm/LDAP/Minio/CSI/LDMS)", PASS,
                           f"{len(found_keys)}/{len(vault_keys)} credential keys found"))
    elif found_keys:
        items.append(_item("Vault service creds (DB/Pulp/DockerHub/Slurm/LDAP/Minio/CSI/LDMS)", WARN,
                           f"{len(found_keys)}/{len(vault_keys)} found: {', '.join(found_keys[:4])}..."))
    else:
        items.append(_item("Vault service creds (DB/Pulp/DockerHub/Slurm/LDAP/Minio/CSI/LDMS)", WARN,
                           "No vault credential keys found in omnia_config.yml"))

    # 6d. Passwordless SSH to SLURM controller
    rc, out, _ = ssh_run("echo ssh_ok", host=SLURM_CONTROLLER, timeout=10, quiet=True)
    if rc == 0 and "ssh_ok" in out:
        items.append(_item("Passwordless SSH to SLURM controller", PASS, "OK"))
    else:
        items.append(_item("Passwordless SSH to SLURM controller", FAIL, "SSH auth failed"))

    # 6e. Post-deploy credential rotation reminder
    items.append(_item("Plan post-deploy credential changes carefully", WARN,
                       "Reminder: plan credential rotation strategy before deploy"))

    return "Credentials & Security", items
