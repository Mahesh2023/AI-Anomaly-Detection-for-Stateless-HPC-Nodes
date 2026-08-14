#!/usr/bin/env python3
"""
Shared SSH utilities with persistent ControlMaster connections and parallel execution.

Usage:
    from ssh_utils import ssh_run, ssh_run_parallel, get_slurm_nodes, get_node_list
"""

from __future__ import annotations

import logging
import shlex
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from utils.circuit_breaker import get_circuit

logger = logging.getLogger(__name__)

from settings import (
    IB_DEVICE,
    IDRAC_PASS,
    OMNIA_CORE,
    SLURM_CONTROLLER,
    SSH_TIMEOUT,
)
from utils.metrics import ssh_commands_total, ssh_failures_total, ssh_latency

# ── Configuration ──────────────────────────────────────────────
CONTROL_DIR: Path = Path(tempfile.gettempdir()) / "ssh_ctl"
CONTROL_DIR.mkdir(exist_ok=True)

# SSH options for fast, persistent connections
_SSH_OPTS: list[str] = [
    "-o", "BatchMode=yes",
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "ConnectTimeout=8",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=3",
    "-o", f"ControlPath={CONTROL_DIR}/%r@%h:%p",
    "-o", "ControlMaster=auto",
    "-o", "ControlPersist=300",
    "-o", "LogLevel=ERROR",
]


def ssh_run(cmd: str, host: str = SLURM_CONTROLLER, timeout: int = SSH_TIMEOUT,
            quiet: bool = False,
            use_circuit_breaker: bool = False) -> tuple[int, str, str]:
    """Run a command over SSH with persistent ControlMaster.

    Args:
        cmd: Command to execute on the remote host.
        host: Target host (user@host or hostname).
        timeout: SSH timeout in seconds.
        quiet: Suppress debug logging.
        use_circuit_breaker: When True, wrap the call with a per-host
            circuit breaker.  If the circuit is open the call fails
            fast with returncode -1 and a ``CircuitOpenError`` message
            in stderr.

    Returns (returncode, stdout, stderr).
    """
    # ── Circuit breaker guard (opt-in) ────────────────────────
    cb = None
    if use_circuit_breaker:
        cb = get_circuit(f"ssh:{host}", failure_threshold=5, recovery_timeout=60.0)
        if not cb.allow_request():
            return -1, "", f"CircuitOpenError: circuit 'ssh:{host}' is OPEN"

    full_cmd: list[str] = ["ssh"] + _SSH_OPTS + [host, cmd]
    if not quiet:
        short_host: str = host.split("@")[-1] if "@" in host else host
        logger.debug("[ssh:%s] %s", short_host, cmd[:120])

    ssh_commands_total.inc()
    _t0 = time.time()
    try:
        r = subprocess.run(full_cmd, capture_output=True, text=True, timeout=timeout)
        rc, stdout, stderr = r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        rc, stdout, stderr = -1, "", f"SSH timeout ({timeout}s)"
    except Exception as e:
        rc, stdout, stderr = -1, "", str(e)
    finally:
        ssh_latency.observe(time.time() - _t0)

    if rc != 0:
        ssh_failures_total.inc()

    # ── Record outcome in circuit breaker ─────────────────────
    if cb is not None:
        if rc == 0:
            cb.record_success()
        else:
            cb.record_failure()

    return rc, stdout, stderr


def ssh_run_on_node(node: str, cmd: str, via: str = SLURM_CONTROLLER,
                    timeout: int = 30, quiet: bool = False) -> tuple[int, str, str]:
    """Run a command on a cluster node via the SLURM controller as jump host.

    Uses the controller's SSH to reach the node directly.
    """
    escaped: str = cmd.replace("'", "'\\''")
    remote_cmd: str = f"ssh -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=no {node} '{escaped}'"
    return ssh_run(remote_cmd, host=via, timeout=timeout, quiet=quiet)


def ssh_run_parallel(node_cmds: list[tuple[str, str]], via: str = SLURM_CONTROLLER,
                     max_workers: int = 8, timeout: int = 30) -> dict[str, tuple[int, str, str]]:
    """Run commands in parallel across multiple nodes.

    Args:
        node_cmds: list of (node_name, command_string) tuples
        via: jump host
        max_workers: parallel threads
        timeout: per-command timeout

    Returns:
        dict of {node_name: (returncode, stdout, stderr)}
    """
    results: dict[str, tuple[int, str, str]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures: dict[Any, str] = {}
        for node, cmd in node_cmds:
            f = pool.submit(ssh_run_on_node, node, cmd, via=via, timeout=timeout, quiet=True)
            futures[f] = node
        for f in as_completed(futures):
            node = futures[f]
            try:
                results[node] = f.result()
            except Exception as e:
                results[node] = (-1, "", str(e))
    return results


def scp_from(host: str, remote_path: str, local_path: str | Path,
             via: str | None = None) -> None:
    """SCP a file from a remote host."""
    Path(local_path).parent.mkdir(parents=True, exist_ok=True)
    if via:
        # Two-hop: fetch to controller, then from controller
        tmp: str = f"/tmp/_scp_{Path(remote_path).name}"
        ssh_run(f"scp -o BatchMode=yes -o StrictHostKeyChecking=no {host}:{shlex.quote(remote_path)} {tmp}", host=via)
        cmd: list[str] = ["scp"] + _SSH_OPTS + [f"{via}:{tmp}", str(local_path)]
    else:
        cmd = ["scp"] + _SSH_OPTS + [f"{host}:{remote_path}", str(local_path)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(f"SCP failed: {r.stderr}")


def get_slurm_nodes() -> list[str]:
    """Get list of SLURM node hostnames from sinfo."""
    rc, out, err = ssh_run("sinfo -N -h -o '%N' | sort -u", quiet=True)
    if rc != 0:
        return []
    return sorted(set(n.strip() for n in out.splitlines() if n.strip()))


def get_node_ib_status(nodes: list[str], ib_dev: str = IB_DEVICE,
                       ib_port: int = 1) -> dict[str, str | None]:
    """Check IB port state on all nodes in parallel. Returns {node: ib_ip_or_None}."""
    cmd: str = (f"ibstat {ib_dev} {ib_port} 2>/dev/null | grep -i 'state:' | head -1; "
           f"ip addr show ib0 2>/dev/null | grep 'inet ' | awk '{{print $2}}' | cut -d/ -f1")
    results: dict[str, tuple[int, str, str]] = ssh_run_parallel([(n, cmd) for n in nodes], max_workers=8, timeout=15)
    ib_map: dict[str, str | None] = {}
    for node, (rc, out, _err) in results.items():
        lines: list[str] = out.strip().splitlines()
        if rc == 0 and lines and "Active" in lines[0]:
            ib_ip: str | None = lines[1].strip() if len(lines) > 1 else None
            ib_map[node] = ib_ip
        else:
            ib_map[node] = None
    return ib_map


def get_bmc_mapping() -> list[dict[str, str]]:
    """Read PXE mapping from omnia_core to get BMC IPs."""
    rc, out, err = ssh_run(
        "cat /opt/omnia/input/project_default/pxe_mapping_file.csv",
        host=OMNIA_CORE, timeout=15, quiet=True,
    )
    if rc != 0:
        raise RuntimeError(f"Failed to read PXE mapping: {err}")

    import csv
    import io
    reader = csv.DictReader(io.StringIO(out))
    nodes: list[dict[str, str]] = []
    for row in reader:
        hostname: str = (row.get("HOSTNAME") or "").strip()
        bmc_ip: str = (row.get("BMC_IP") or "").strip()
        admin_ip: str = (row.get("ADMIN_IP") or "").strip()
        service_tag: str = (row.get("SERVICE_TAG") or "").strip()
        bmc_mac: str = (row.get("BMC_MAC") or "").strip()
        func_group: str = (row.get("FUNCTIONAL_GROUP_NAME") or "").strip()
        if hostname and bmc_ip:
            nodes.append({
                "hostname": hostname, "bmc_ip": bmc_ip, "admin_ip": admin_ip,
                "service_tag": service_tag, "bmc_mac": bmc_mac,
                "functional_group": func_group,
            })
    return nodes


def redfish_get(bmc_ip: str, path: str, user: str = "root",
                passwd: str | None = None, timeout: int = 15) -> dict[str, Any] | None:
    """Query Redfish endpoint via omnia_core (which can reach BMC IPs)."""
    if passwd is None:
        passwd = IDRAC_PASS
    if not passwd:
        raise ValueError("IDRAC_PASS not configured in settings")
    url: str = f"https://{bmc_ip}{path}"
    curl_cmd: str = (
        f"curl -sk -u {user}:{passwd} "
        f"--connect-timeout {timeout} --max-time {timeout + 5} '{url}'"
    )
    rc, out, err = ssh_run(curl_cmd, host=OMNIA_CORE, timeout=timeout + 10, quiet=True)
    if rc != 0 or not out:
        return None
    try:
        import json
        return json.loads(out)
    except Exception:
        return None


def redfish_get_parallel(bmc_ip_paths: list[tuple[str, str, str]], user: str = "root",
                         passwd: str | None = None, max_workers: int = 6,
                         timeout: int = 15) -> dict[str, dict[str, Any] | None]:
    """Query multiple Redfish endpoints in parallel.

    Args:
        bmc_ip_paths: list of (label, bmc_ip, path) tuples

    Returns:
        dict of {label: json_data_or_None}
    """

    if passwd is None:
        passwd = IDRAC_PASS
    if not passwd:
        raise ValueError("IDRAC_PASS not configured in settings")

    def _fetch(label: str, bmc_ip: str, path: str) -> tuple[str, dict[str, Any] | None]:
        data: dict[str, Any] | None = redfish_get(bmc_ip, path, user=user, passwd=passwd, timeout=timeout)
        return label, data

    results: dict[str, dict[str, Any] | None] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_fetch, lbl, ip, p) for lbl, ip, p in bmc_ip_paths]
        for f in as_completed(futures):
            try:
                lbl, data = f.result()
                results[lbl] = data
            except Exception:
                pass
    return results


def cleanup_control_sockets() -> None:
    """Clean up stale SSH control sockets."""
    for f in CONTROL_DIR.glob("*"):
        try:
            f.unlink()
        except Exception:
            pass
