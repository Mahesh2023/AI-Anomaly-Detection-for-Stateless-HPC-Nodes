"""Check 9 — CSI & Telemetry."""

from __future__ import annotations

from ssh_utils import OMNIA_CORE, get_bmc_mapping, redfish_get, ssh_run

from .helpers import PASS, SKIP, WARN, _item


def check_csi_telemetry():
    items = []

    # 9a. SmartConnect DNS zone
    rc, out, _ = ssh_run(
        "grep -iE 'smartconnect|powerscale_dns|csi_powerscale' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("SmartConnect DNS zone for CSI/PowerScale", PASS,
                           out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("SmartConnect DNS zone for CSI/PowerScale", WARN,
                           "No SmartConnect/CSI PowerScale entry in omnia_config.yml"))

    # 9b. CSI values in omnia_config.yml
    rc, out, _ = ssh_run(
        "grep -iE 'csi_driver|csi_powerscale|csi_enabled|enable_csi' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -5",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        lines = out.strip().splitlines()
        items.append(_item("CSI values defined in omnia_config.yml", PASS,
                           f"{len(lines)} CSI-related entries found"))
    else:
        items.append(_item("CSI values defined in omnia_config.yml", WARN,
                           "No CSI entries found in omnia_config.yml"))

    # 9c. auth_basic / CSI credentials
    rc, out, _ = ssh_run(
        "grep -iE 'auth_basic|csi_username|csi_password|powerscale_user' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("auth_basic / CSI credentials configured", PASS,
                           f"Found: {out.strip().splitlines()[0][:60]}"))
    else:
        items.append(_item("auth_basic / CSI credentials configured", WARN,
                           "No auth_basic/CSI credential entries found"))

    # 9d. iDRAC telemetry enabled
    try:
        nodes = get_bmc_mapping()
        if nodes:
            bmc_ip = nodes[0]["bmc_ip"]
            data = redfish_get(bmc_ip, "/redfish/v1/Managers/iDRAC.Embedded.1/Attributes")
            if data:
                attrs = data.get("Attributes", {})
                telem = attrs.get("Telemetry.1.EnableTelemetry", "")
                if telem and str(telem).lower() in ("enabled", "true", "1"):
                    items.append(_item("iDRAC telemetry enabled", PASS,
                                       f"Telemetry={telem} on {nodes[0]['hostname']}"))
                else:
                    items.append(_item("iDRAC telemetry enabled", WARN,
                                       f"Telemetry attribute: {telem or 'not found'}"))
            else:
                items.append(_item("iDRAC telemetry enabled", WARN,
                                   "Could not query iDRAC attributes"))
    except Exception as e:
        items.append(_item("iDRAC telemetry enabled", SKIP, str(e)))

    # 9e. Telemetry streaming interval
    rc, out, _ = ssh_run(
        "grep -iE 'telemetry_interval|streaming_interval|collection_interval' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -2",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("Telemetry streaming interval configured", PASS,
                           out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("Telemetry streaming interval configured", WARN,
                           "No telemetry interval setting found -- using defaults"))

    # 9f. LDMS installed
    rc, out, _ = ssh_run(
        "rpm -q ovis-ldms 2>/dev/null || which ldmsd 2>/dev/null",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if rc == 0 and out.strip() and "not installed" not in out:
        items.append(_item("LDMS installed on OIM", PASS, out.strip().splitlines()[0]))
    else:
        items.append(_item("LDMS installed on OIM", WARN,
                           "LDMS not detected on OIM -- will be installed during deploy"))

    # 9g. LDMS aggregator/sampler config
    rc, out, _ = ssh_run(
        "grep -iE 'ldms_aggregator|ldms_sampler|ldmsd_config' "
        "/opt/omnia/input/project_default/omnia_config.yml 2>/dev/null | head -3",
        host=OMNIA_CORE, timeout=10, quiet=True,
    )
    if out.strip():
        items.append(_item("LDMS aggregator/sampler config", PASS,
                           out.strip().splitlines()[0][:80]))
    else:
        items.append(_item("LDMS aggregator/sampler config", WARN,
                           "No LDMS aggregator/sampler config found -- configure before deploy"))

    return "CSI & Telemetry", items
