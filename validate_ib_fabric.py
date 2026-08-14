#!/usr/bin/env python3
"""
InfiniBand Fabric Pre-Flight Validation — All Nodes

Discovers every SLURM node, SSHes to each one (via the head node),
runs the full IB checklist, and returns per-node structured results
including the IB interface IP.

Checks per node:
  1. IB ports ACTIVE (ibstat) — detects HDR / NDR speed
  2. RDMA devices present (ibv_devices)
  3. RDMA links ACTIVE (rdma link show)
  4. Subnet Manager (sminfo — run once from head, shown on every node)
  5. IPoIB mode (sysfs — SKIP on MLNX_OFED >= 23.07)
  6. IPoIB MTU vs SM path MTU
  7. NIC firmware consistency (ibstat)
"""
from __future__ import annotations

import concurrent.futures
import re
import shlex
import subprocess
from datetime import datetime, timezone

from benchmarks._slurm import run_ssh as _ssh_raw
from checks.helpers import FAIL, PASS, SKIP, WARN
from settings import SLURM_CONTROLLER

REMOTE_HOST = SLURM_CONTROLLER


def _re_ofed_ver(ver_str):
    """Return re match with groups (major, minor) from OFED version string, or None."""
    return re.search(r'(\d+)[\.\-](\d+)', ver_str)


# ── SSH helpers ───────────────────────────────────────────────────────────

def _ssh(cmd, host=REMOTE_HOST, timeout=30):
    """SSH to host and run cmd via shared SLURM SSH helper."""
    return _ssh_raw(cmd, host=host, timeout=timeout, quiet=True)


def _make_node_ssh(node_addr, head=REMOTE_HOST):
    """Return an ssh_fn that runs commands on node_addr via the head node."""
    def ssh_fn(cmd, timeout=30):
        inner = f'bash -lc {shlex.quote(cmd)}'
        outer = (
            f'ssh -o BatchMode=yes -o StrictHostKeyChecking=no '
            f'-o ConnectTimeout=10 root@{node_addr} {shlex.quote(inner)}'
        )
        return _ssh(outer, host=head, timeout=timeout + 15)
    return ssh_fn


# ── Individual checks ─────────────────────────────────────────────────────

def check_ib_ports(ssh_fn=None):
    """All IB ports should be ACTIVE at HDR (200 Gb/s)."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("ibstat 2>/dev/null")
    if rc != 0 or not out.strip():
        return FAIL, "ibstat command unavailable or failed — is OFED installed?", []

    ports, current = [], {}
    for raw in out.splitlines():
        line = raw.strip()
        if re.match(r'^Port \d+', line):
            if current:
                ports.append(current)
            current = {"port": line.rstrip(":")}
        for key, attr in (("State:", "state"), ("Physical state:", "phys"),
                          ("Rate:", "rate"), ("Link layer:", "link"),
                          ("Firmware version:", "fw")):
            if line.startswith(key):
                current[attr] = line.split(":", 1)[1].strip()
    if current:
        ports.append(current)

    if not ports:
        return FAIL, "No IB ports found in ibstat output", []

    ib_ports   = [p for p in ports if p.get("link", "").upper() == "INFINIBAND"]
    active     = [p for p in ib_ports if p.get("state", "").lower() == "active"]
    init_ports = [p for p in ib_ports if "init" in p.get("state", "").lower()]

    def _rate_gbps(p):
        try:
            return int(p.get("rate", "0").split()[0])
        except (ValueError, IndexError):
            return 0

    hdr_or_ndr = [p for p in active if _rate_gbps(p) >= 200]   # HDR=200, NDR=400
    edr        = [p for p in active if 100 <= _rate_gbps(p) < 200]

    details = [
        f"{p['port']}: state={p.get('state','?')}  rate={p.get('rate','?')} Gb/s  phys={p.get('phys','?')}"
        for p in ib_ports
    ]

    if init_ports:
        return FAIL, (
            f"{len(init_ports)} port(s) INITIALIZING — do not proceed with storage mounts"
        ), details

    if not active:
        return FAIL, f"No ACTIVE IB ports ({len(ib_ports)} ports found)", details

    if hdr_or_ndr:
        rate_val = _rate_gbps(hdr_or_ndr[0])
        speed    = "NDR 400Gb/s" if rate_val >= 400 else "HDR 200Gb/s"
        msg = f"{len(active)}/{len(ib_ports)} ports ACTIVE · {len(hdr_or_ndr)} at {speed}"
        return PASS, msg, details
    if edr:
        return WARN, (
            f"{len(active)}/{len(ib_ports)} ports ACTIVE at EDR (100Gb/s) — expected HDR/NDR"
        ), details
    if active:
        return WARN, (
            f"{len(active)}/{len(ib_ports)} ports ACTIVE but speed below EDR — check cable/switch"
        ), details

    return WARN, f"{len(active)}/{len(ib_ports)} ports ACTIVE", details


def check_ipoib_mode(ssh_fn=None):
    """IPoIB connected mode check — skipped on MLNX_OFED ≥ 23.07 (driver removed support)."""
    _fn = ssh_fn or _ssh
    # Detect OFED version first
    rc_ofed, ofed_out, _ = _fn("ofed_info -s 2>/dev/null || echo UNKNOWN")
    ofed_ver = ofed_out.strip().split()[0] if ofed_out.strip() else "UNKNOWN"

    # Parse major version — MLNX_OFED-23.07 and above removed connected mode
    m = _re_ofed_ver(ofed_ver)
    if m:
        major, minor = int(m.group(1)), int(m.group(2))
        if (major, minor) >= (23, 7):
            return SKIP, (
                f"Connected mode removed in MLNX_OFED ≥ 23.07 (detected: {ofed_ver}) — "
                "datagram mode is the only supported IPoIB transport"
            ), [f"OFED: {ofed_ver}"]

    # For older OFED, check sysfs mode
    rc, out, _ = _fn(
        "for iface in $(ls /sys/class/net/ 2>/dev/null | grep '^ib' | sort | head -5); do "
        "  f=/sys/class/net/$iface/mode; "
        "  [ -f $f ] && echo \"$iface=$(cat $f)\" && break; "
        "  echo \"$iface=NO_MODE_FILE\"; "
        "done"
    )
    if rc != 0 or not out.strip():
        return WARN, "No IPoIB interface (ibN) found — IPoIB may not be configured", []

    lines = out.strip().splitlines()
    for line in lines:
        if "=" in line:
            iface, mode = line.split("=", 1)
            mode = mode.strip()
            if mode == "connected":
                return PASS, f"{iface}: mode=connected ✓", [line]
            return WARN, (
                f"{iface}: mode={mode} (expected: connected) — "
                "set via: echo connected > /sys/class/net/{iface}/mode"
            ), [line]

    ifaces = [l for l in lines if l.strip()]
    if ifaces:
        return WARN, (
            f"IPoIB interface(s) present ({', '.join(ifaces)}) but mode unreadable"
        ), ifaces
    return WARN, "No IPoIB interfaces found — check OFED configuration", []


def check_ipoib_mtu(ssh_fn=None):
    """IPoIB MTU — validates against actual SM path MTU (path_mtu - 4 bytes IPoIB header)."""
    _fn = ssh_fn or _ssh
    # Get SM path MTU from ibv_devinfo
    rc_dev, dev_out, _ = _fn(
        "ibv_devinfo -d mlx5_0 -i 1 2>/dev/null | grep active_mtu | awk '{print $2}'"
    )
    sm_path_mtu_bytes = 0
    if rc_dev == 0 and dev_out.strip():
        # ibv_devinfo reports MTU in bytes (e.g. 4096)
        try:
            sm_path_mtu_bytes = int(dev_out.strip().split()[0])
        except (ValueError, IndexError):
            pass
    # IPoIB datagram max = path_mtu - 4 byte header
    expected_mtu = sm_path_mtu_bytes - 4 if sm_path_mtu_bytes >= 8 else 4092

    rc, out, _ = _fn(
        "for iface in $(ls /sys/class/net/ 2>/dev/null | grep '^ib' | sort | head -5); do "
        "  mtu=$(ip link show $iface 2>/dev/null | awk '/mtu/ {print $5}'); "
        "  [ -n \"$mtu\" ] && echo \"$iface=$mtu\" && break; "
        "done"
    )
    out = out.strip()
    if not out or rc != 0:
        return WARN, "Cannot read IPoIB MTU — no ibN interface found", []

    for line in out.splitlines():
        if "=" in line:
            iface, mtu_str = line.split("=", 1)
            try:
                mtu = int(mtu_str.strip())
            except ValueError:
                return WARN, f"Cannot parse MTU from: {line}", [line]

            # Infer the SM-assigned path record MTU from the driver-set interface MTU
            # (driver sets iface MTU = path_record_mtu - 4, so we can recover it)
            inferred_path_mtu = mtu + 4
            port_cap_note = (
                f"port supports {sm_path_mtu_bytes}B but SM path records use {inferred_path_mtu}B"
                if sm_path_mtu_bytes > inferred_path_mtu else f"SM path MTU={inferred_path_mtu}B"
            )

            if mtu == expected_mtu:
                return PASS, f"{iface}: MTU={mtu} ✓  ({port_cap_note})", [line]

            if sm_path_mtu_bytes > inferred_path_mtu:
                # Port can do more — SM path records are the bottleneck
                return WARN, (
                    f"{iface}: MTU={mtu} — {port_cap_note} — "
                    f"reconfigure switch SM to advertise {sm_path_mtu_bytes}B path records "
                    f"to reach MTU {expected_mtu}"
                ), [line]

            return WARN, (
                f"{iface}: MTU={mtu} — expected {expected_mtu} ({port_cap_note})"
            ), [line]

    return WARN, f"MTU parse failed: {out[:120]}", []


def check_subnet_manager(ssh_fn=None):
    """Exactly one Subnet Manager must be active on the fabric."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("sminfo 2>/dev/null || echo __SMINFO_MISSING__")
    out_s = out.strip()

    if "__SMINFO_MISSING__" not in out_s and rc == 0 and out_s:
        # sminfo output present — parse SM LID / priority
        if re.search(r'smlid\s*\d+', out_s, re.IGNORECASE) or \
           re.search(r'sm lid\s*\d+', out_s, re.IGNORECASE):
            sm_line = next((l for l in out_s.splitlines() if l.strip()), out_s[:120])
            return PASS, f"SM active: {sm_line.strip()}", [out_s[:200]]
        return WARN, f"sminfo returned unexpected output: {out_s[:120]}", []

    # Fall back to checking for opensm process
    rc2, out2, _ = _fn("pgrep -x opensm 2>/dev/null | wc -l || echo 0")
    try:
        count = int(out2.strip())
    except ValueError:
        count = 0

    if count == 1:
        return PASS, "OpenSM running (1 process) — switch-based SM preferred for HDR", []
    if count > 1:
        return FAIL, (
            f"Multiple opensm instances ({count}) — fabric instability risk, keep exactly one"
        ), []
    # Check if switch-based SM via ibnetdiscover
    rc3, out3, _ = _fn(
        "ibnetdiscover 2>/dev/null | grep -i 'subnet manager' | head -3 || true"
    )
    if out3.strip():
        return PASS, "SM detected via ibnetdiscover (switch-based)", [out3.strip()[:200]]

    return WARN, "SM status unknown — sminfo unavailable and no opensm process found", []


def check_rdma_links(ssh_fn=None):
    """RDMA links should be ACTIVE (rdma link show)."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("rdma link show 2>/dev/null || echo __RDMA_MISSING__")
    if "__RDMA_MISSING__" in out or rc != 0:
        # Fall back to ibv_devinfo
        rc2, out2, _ = _fn("ibv_devinfo 2>/dev/null | grep -E 'hca_id|port_state|active_width'")
        if rc2 == 0 and out2.strip():
            active = out2.lower().count("port_active")
            if active > 0:
                return PASS, f"{active} RDMA port(s) PORT_ACTIVE via ibv_devinfo", \
                       out2.splitlines()[:8]
            return WARN, "ibv_devinfo found but no PORT_ACTIVE state", out2.splitlines()[:4]
        return WARN, "rdma link show and ibv_devinfo both unavailable", []

    lines = [l for l in out.splitlines() if l.strip()]
    active_lines = [l for l in lines if "ACTIVE" in l.upper()]
    if active_lines:
        return PASS, f"{len(active_lines)} RDMA link(s) ACTIVE", active_lines[:6]
    return FAIL, "No ACTIVE RDMA links in rdma link show output", lines[:4]


def check_firmware_consistency(ssh_fn=None):
    """All IB NICs on the node should run identical firmware."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("ibstat 2>/dev/null | grep 'Firmware version'")
    if rc != 0 or not out.strip():
        return SKIP, "Cannot read firmware versions — ibstat unavailable", []

    versions = list({l.split(":", 1)[1].strip() for l in out.splitlines() if ":" in l})
    raw_lines = [l.strip() for l in out.splitlines() if l.strip()]

    if not versions:
        return SKIP, "No firmware version lines found in ibstat output", []
    if len(versions) == 1:
        return PASS, f"Firmware consistent across adapters: {versions[0]}", raw_lines
    return WARN, (
        f"Mixed firmware versions detected ({len(versions)} different) — "
        "upgrade all adapters to the same version before production"
    ), raw_lines


def check_ibv_devices(ssh_fn=None):
    """OFED / rdma-core: ibv_devices should list at least one RDMA device."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("ibv_devices 2>/dev/null || echo __MISSING__")
    if "__MISSING__" in out or rc != 0:
        return FAIL, "ibv_devices not found — install MLNX_OFED or rdma-core", []

    lines = [l.strip() for l in out.splitlines() if l.strip() and "device" not in l.lower()]
    if lines:
        return PASS, f"{len(lines)} RDMA device(s) found: {', '.join(lines)}", lines
    return WARN, "ibv_devices returned no devices", []


def check_ipmi_access(ssh_fn=None):
    """§3 IPMI/iDRAC — verify IPMI over LAN is accessible on the node."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("ipmitool -I open mc info 2>/dev/null || echo __IPMI_FAIL__")
    out_s = out.strip()
    if "__IPMI_FAIL__" in out_s or rc != 0 or not out_s:
        # Try ipmi-raw as fallback
        rc2, out2, _ = _fn("ipmitool -I open chassis status 2>/dev/null || echo __IPMI_FAIL__")
        if "__IPMI_FAIL__" in out2 or rc2 != 0:
            return WARN, "IPMI not accessible — ensure ipmitool is installed and IPMI module loaded", []
    fw_line = next((l.strip() for l in out_s.splitlines()
                    if "firmware" in l.lower() or "manufacturer" in l.lower()), "")
    return PASS, f"IPMI accessible — {fw_line}" if fw_line else "IPMI accessible ✓", [out_s[:200]]


def check_ib_error_counters(ssh_fn=None):
    """§9 Monitoring — IB error counters should be zero (perfquery)."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn("perfquery 2>/dev/null || echo __PERFQUERY_MISSING__")
    if "__PERFQUERY_MISSING__" in out or rc != 0:
        return WARN, "perfquery not available — install infiniband-diags to monitor error counters", []

    error_fields = {
        "SymbolErrorCounter":      0,
        "LinkErrorRecoveryCounter": 0,
        "LinkDownedCounter":        0,
        "PortRcvErrors":            0,
        "PortXmitDiscards":         0,
    }
    for line in out.splitlines():
        for field in error_fields:
            if line.strip().startswith(field):
                try:
                    error_fields[field] = int(line.split(".")[-1].strip())
                except ValueError:
                    pass

    non_zero = {k: v for k, v in error_fields.items() if v > 0}
    details = [f"{k}: {v}" for k, v in error_fields.items()]

    if not non_zero:
        return PASS, "IB error counters all zero ✓", details
    critical = {k: v for k, v in non_zero.items()
                if k in ("SymbolErrorCounter", "PortRcvErrors", "LinkDownedCounter")}
    if critical:
        return FAIL, (
            "Critical IB errors: " + ", ".join(f"{k}={v}" for k, v in critical.items())
        ), details
    return WARN, (
        "Non-critical IB counters non-zero: " + ", ".join(f"{k}={v}" for k, v in non_zero.items())
    ), details


def check_firewall_disabled(ssh_fn=None):
    """§10 Guardrails — firewall (firewalld/iptables) should be inactive during benchmarks."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn(
        "systemctl is-active firewalld 2>/dev/null; "
        "echo __IPTABLES__; "
        "iptables -L INPUT --line-numbers -n 2>/dev/null | grep -c ACCEPT || echo 0"
    )
    lines = out.strip().splitlines()
    fw_status = lines[0].strip() if lines else "unknown"

    if fw_status == "active":
        return WARN, (
            "firewalld is ACTIVE — disable during benchmarks: systemctl stop firewalld"
        ), [f"firewalld: {fw_status}"]
    if fw_status in ("inactive", "failed", "unknown"):
        return PASS, f"firewalld inactive ✓ (status: {fw_status})", [f"firewalld: {fw_status}"]

    return PASS, f"Firewall status: {fw_status}", [f"firewalld: {fw_status}"]


def check_benchmark_tools(ssh_fn=None):
    """§8 Benchmarking — required tools (ib_write_bw, ib_read_bw, perftest) must be installed."""
    _fn = ssh_fn or _ssh
    rc, out, _ = _fn(
        "for t in ib_write_bw ib_read_bw ib_send_lat ib_write_lat; do "
        "  which $t 2>/dev/null && echo \"FOUND:$t\" || echo \"MISSING:$t\"; "
        "done"
    )
    found   = [l.split(":", 1)[1] for l in out.splitlines() if l.startswith("FOUND:")]
    missing = [l.split(":", 1)[1] for l in out.splitlines() if l.startswith("MISSING:")]

    if not missing:
        return PASS, f"All perftest tools present: {', '.join(found)}", found
    if found:
        return WARN, (
            f"Some perftest tools missing: {', '.join(missing)} — install perftest package"
        ), out.splitlines()
    return FAIL, "No perftest tools found — install perftest package (ib_write_bw etc.)", []


def check_vast_reachability(ssh_fn=None):
    """§7 VAST Storage — VAST not yet available; check is a placeholder."""
    return SKIP, (
        "VAST storage not yet deployed — this check will ping the VAST IPoIB IP once hardware arrives"
    ), []


# ── Orchestrator ──────────────────────────────────────────────────────────

_ALL_CHECKS = [
    # §2 Firmware
    ("NIC Firmware Consistency",      "firmware",        check_firmware_consistency),
    # §3 IPMI
    ("IPMI / iDRAC Access",           "ipmi_access",     check_ipmi_access),
    # §4 IB Fabric
    ("IB Ports Active (HDR/NDR)",     "ib_ports",        check_ib_ports),
    ("Subnet Manager (exactly one)",  "sm_status",       check_subnet_manager),
    # §5 OS & IPoIB
    ("IPoIB Mode",                    "ipoib_mode",      check_ipoib_mode),
    ("IPoIB MTU",                     "ipoib_mtu",       check_ipoib_mtu),
    # §6 IB Validation
    ("RDMA Devices (ibv_devices)",    "ibv_devices",     check_ibv_devices),
    ("RDMA Links Active",             "rdma_links",      check_rdma_links),
    # §7 VAST
    ("VAST Storage Reachability",     "vast_reach",      check_vast_reachability),
    # §8 Benchmarking tools
    ("Perftest Tools Installed",      "benchmark_tools", check_benchmark_tools),
    # §9 Monitoring
    ("IB Error Counters",             "ib_errors",       check_ib_error_counters),
    # §10 Guardrails
    ("Firewall Disabled",             "firewall",        check_firewall_disabled),
]


def _run_checks_with(ssh_fn, node_name, node_addr):
    """Run all checks using ssh_fn, return per-node result dict."""
    # Also grab IB interface IP from this node
    _, ip_out, _ = ssh_fn(
        "for iface in $(ls /sys/class/net/ 2>/dev/null | grep '^ib' | sort | head -5); do "
        "  ip=$(ip addr show $iface 2>/dev/null | awk '/inet / {print $2}' | head -1); "
        "  [ -n \"$ip\" ] && echo \"${iface}:${ip}\" && break; "
        "done"
    )
    ib_ip = ip_out.strip().split(":", 1)[-1].split("/")[0] if ip_out.strip() else ""

    checks, overall = [], PASS
    for label, key, func in _ALL_CHECKS:
        try:
            status, message, details = func(ssh_fn=ssh_fn)
        except subprocess.TimeoutExpired:
            status, message, details = FAIL, "SSH timed out", []
        except Exception as exc:
            status, message, details = FAIL, f"Error: {exc}", []

        checks.append({
            "key": key, "label": label, "status": status,
            "message": message,
            "details": details if isinstance(details, list) else [str(details)],
        })
        if status == FAIL:
            overall = FAIL
        elif status == WARN and overall != FAIL:
            overall = WARN

    return {
        "node":    node_name,
        "addr":    node_addr,
        "ib_ip":   ib_ip,
        "overall": overall,
        "checks":  checks,
    }


def get_cluster_nodes(head=REMOTE_HOST):
    """
    Query SLURM for all compute nodes and their management IPs.
    Returns list of (node_name, node_addr) tuples.
    """
    rc, out, _ = _ssh(
        "scontrol show nodes -o 2>/dev/null | "
        "awk '{n=\"\"; a=\"\"; "
        "for(i=1;i<=NF;i++){"
        "  split($i,x,\"=\"); "
        "  if(x[1]==\"NodeName\") n=x[2]; "
        "  if(x[1]==\"NodeAddr\") a=x[2]"
        "} if(n && a) print n,a}'",
        host=head,
    )
    nodes = []
    for line in out.strip().splitlines():
        parts = line.split()
        if len(parts) >= 2:
            nodes.append((parts[0], parts[1]))
    # Deduplicate while preserving order
    seen = set()
    unique = []
    for n, a in nodes:
        if n not in seen:
            seen.add(n)
            unique.append((n, a))
    return unique


def run_all_nodes(head=REMOTE_HOST, max_workers=8):
    """
    Run IB pre-flight checks on every SLURM node in parallel.

    Returns:
        {
          "timestamp": str,
          "head":      str,
          "overall":   "pass" | "warn" | "fail",
          "nodes": [
            {
              "node": str, "addr": str, "ib_ip": str,
              "overall": str,
              "checks": [ {"key", "label", "status", "message", "details"}, ... ]
            }, ...
          ]
        }
    """
    nodes = get_cluster_nodes(head)
    if not nodes:
        # Fall back to head node itself
        nodes = [("head", head.split("@")[-1])]

    def _check_node(args):
        node_name, node_addr = args
        ssh_fn = _make_node_ssh(node_addr, head=head)
        return _run_checks_with(ssh_fn, node_name, node_addr)

    node_results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(_check_node, n): n for n in nodes}
        for fut in concurrent.futures.as_completed(futures):
            try:
                node_results.append(fut.result())
            except Exception as exc:
                node_name, node_addr = futures[fut]
                node_results.append({
                    "node": node_name, "addr": node_addr, "ib_ip": "",
                    "overall": FAIL,
                    "checks": [{"key": "connect", "label": "SSH Connect",
                                "status": FAIL, "message": str(exc), "details": []}],
                })

    # Sort by node name
    node_results.sort(key=lambda r: r["node"])

    overall = PASS
    for nr in node_results:
        if nr["overall"] == FAIL:
            overall = FAIL
        elif nr["overall"] == WARN and overall != FAIL:
            overall = WARN

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "head":      head,
        "overall":   overall,
        "nodes":     node_results,
    }


def run_all_checks(host=REMOTE_HOST):
    """Backward-compat: run checks on a single host (wraps run_all_nodes for one node)."""
    result = run_all_nodes(head=host, max_workers=1)
    if result["nodes"]:
        n = result["nodes"][0]
        return {
            "timestamp": result["timestamp"],
            "host":      n["addr"],
            "overall":   n["overall"],
            "checks":    n["checks"],
        }
    return {"timestamp": result["timestamp"], "host": host,
            "overall": FAIL, "checks": []}


if __name__ == "__main__":
    import json
    print(json.dumps(run_all_checks(), indent=2))
