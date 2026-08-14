"""Check 3 — Storage Requirements."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, ssh_run

from .helpers import FAIL, PASS, SKIP, WARN, _item


def check_storage():
    items = []

    # 3a. PowerScale NFS >=500GB
    rc, out, _ = ssh_run(
        "df -BG /opt/omnia 2>/dev/null | tail -1 | awk '{print $2}'",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if rc == 0 and out.strip():
        try:
            size_gb = int(out.strip().replace("G", ""))
            if size_gb >= 500:
                items.append(_item("PowerScale NFS >=500GB", PASS, f"Total: {size_gb}GB"))
            else:
                items.append(_item("PowerScale NFS >=500GB", WARN, f"Total: {size_gb}GB -- recommended >=500GB"))
        except ValueError:
            items.append(_item("PowerScale NFS >=500GB", WARN, f"Could not parse size: {out.strip()}"))
    else:
        items.append(_item("PowerScale NFS >=500GB", SKIP, "Cannot check -- /opt/omnia not mounted"))

    # 3b. NFS export options
    rc, out, _ = ssh_run(
        "showmount -e localhost 2>/dev/null | head -5; exportfs -v 2>/dev/null | head -5; "
        "mount | grep /opt/omnia 2>/dev/null",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    opts_found = [opt for opt in ["no_root_squash", "rw", "sync", "no_subtree_check"] if opt in out]
    if len(opts_found) >= 2:
        items.append(_item("NFS export options (rw,sync,no_root_squash,no_subtree_check)", PASS,
                           f"Detected: {', '.join(opts_found)}"))
    elif opts_found:
        items.append(_item("NFS export options (rw,sync,no_root_squash,no_subtree_check)", WARN,
                           f"Only found: {', '.join(opts_found)} -- verify remaining on NFS server"))
    else:
        items.append(_item("NFS export options (rw,sync,no_root_squash,no_subtree_check)", WARN,
                           "Could not confirm export options -- verify on NFS server"))

    # 3b2. /opt/omnia perms 755
    rc, out, _ = ssh_run("stat -c '%a' /opt/omnia 2>/dev/null", host=OMNIA_CORE, timeout=10, quiet=True)
    if out.strip() == "755":
        items.append(_item("/opt/omnia permissions 755", PASS, "Permissions: 755"))
    elif out.strip():
        items.append(_item("/opt/omnia permissions 755", WARN, f"Permissions: {out.strip()} -- expected 755"))
    else:
        items.append(_item("/opt/omnia permissions 755", SKIP, "Cannot check"))

    # 3c. Sub-dir mounts; root ownership
    rc, out, _ = ssh_run("ls -la /opt/omnia/ 2>/dev/null | head -8", host=OMNIA_CORE, timeout=10, quiet=True)
    if out.strip() and "root" in out:
        sub_dirs = [l for l in out.strip().splitlines() if l.startswith("d")]
        items.append(_item("Sub-dir mounts enabled; root user/group", PASS,
                           f"{len(sub_dirs)} subdirectories under /opt/omnia, root-owned"))
    elif out.strip():
        items.append(_item("Sub-dir mounts enabled; root user/group", WARN,
                           "Dir accessible but root ownership not confirmed"))
    else:
        items.append(_item("Sub-dir mounts enabled; root user/group", FAIL, "/opt/omnia not accessible"))

    # 3d. /opt/omnia writable
    rc, out, _ = ssh_run(
        "touch /opt/omnia/.precheck_test && rm -f /opt/omnia/.precheck_test && echo writable",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if "writable" in out:
        items.append(_item("Mount shared path /opt/omnia on OIM writable", PASS, "Write test succeeded"))
    else:
        items.append(_item("Mount shared path /opt/omnia on OIM writable", FAIL, "Write test failed"))

    # 3e. offline_repo space ~500GB available
    rc, out, _ = ssh_run(
        "df -BG /opt/omnia 2>/dev/null | tail -1 | awk '{print $4}'",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if rc == 0 and out.strip():
        try:
            avail_gb = int(out.strip().replace("G", ""))
            if avail_gb >= 500:
                items.append(_item("offline_repo space ~500GB available", PASS, f"Available: {avail_gb}GB"))
            else:
                items.append(_item("offline_repo space ~500GB available", WARN,
                                   f"Available: {avail_gb}GB -- need ~500GB for offline_repo"))
        except ValueError:
            items.append(_item("offline_repo space ~500GB available", WARN, f"Parse error: {out.strip()}"))
    else:
        items.append(_item("offline_repo space ~500GB available", SKIP, "Cannot determine"))

    return "Storage Requirements", items
