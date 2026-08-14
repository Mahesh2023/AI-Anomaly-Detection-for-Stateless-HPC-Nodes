#!/usr/bin/env python3
"""
IB Perftest — Direct SSH execution (no SLURM).

Discovers IB-active nodes, runs ib_write_bw / ib_read_bw between pairs
via direct SSH, and saves structured results to outputs/.

Usage:
    python run_perftest.py
    python run_perftest.py --duration 5 --msg-size 65536
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ssh_utils import (
    get_node_ib_status,
    get_slurm_nodes,
    ssh_run_on_node,
)

try:
    from settings import IB_DEVICE, OUTPUTS_DIR
    IB_DEV = IB_DEVICE
except ImportError:
    OUTPUTS_DIR = Path(__file__).parent / "outputs"
    IB_DEV = "mlx5_0"
IB_PORT = 1
DEFAULT_DURATION = 5
DEFAULT_MSG_SIZE = 65536


def discover_ib_nodes() -> dict[str, str]:
    """Find all nodes with active IB ports and their IB IPs."""
    print("[perftest] Discovering SLURM nodes...")
    nodes = get_slurm_nodes()
    if not nodes:
        raise RuntimeError("No SLURM nodes found")
    print(f"[perftest] Found {len(nodes)} nodes, checking IB status...")

    ib_map = get_node_ib_status(nodes, ib_dev=IB_DEV, ib_port=IB_PORT)
    active = {n: ip for n, ip in ib_map.items() if ip}
    inactive = [n for n, ip in ib_map.items() if not ip]

    print(f"[perftest] IB active: {len(active)}, inactive: {len(inactive)}")
    for n in sorted(active):
        print(f"  ✓ {n} -> {active[n]}")
    for n in inactive:
        print(f"  ✗ {n} -> no IB")

    return active


def run_pair_test(server: str, client: str, server_ib_ip: str, duration: int = 5, msg_size: int = 65536) -> dict[str, Any]:
    """Run ib_write_bw and ib_read_bw between a server/client pair via direct SSH."""
    result = {
        "server": server,
        "client": client,
        "server_ib_ip": server_ib_ip,
        "ib_write_bw": {"status": "failed", "bandwidth_gbps": None},
        "ib_read_bw": {"status": "failed", "bandwidth_gbps": None},
    }

    for test_name, test_cmd in [("ib_write_bw", "ib_write_bw"), ("ib_read_bw", "ib_read_bw")]:
        try:
            # Start server in background on the server node
            server_cmd = (
                f"nohup {test_cmd} -d {IB_DEV} -i {IB_PORT} -s {msg_size} "
                f"-D {duration} --report_gbits "
                f"> /tmp/_perftest_srv_{test_name}.out 2>&1 & "
                f"echo PID=$!; sleep 0.5"
            )
            rc_s, out_s, _ = ssh_run_on_node(server, server_cmd, timeout=10, quiet=True)
            srv_pid = ""
            for line in out_s.splitlines():
                if line.startswith("PID="):
                    srv_pid = line.split("=")[1].strip()

            # Give server a moment to bind
            time.sleep(1)

            # Run client connecting to server's IB IP
            client_cmd = (
                f"{test_cmd} -d {IB_DEV} -i {IB_PORT} -s {msg_size} "
                f"-D {duration} --report_gbits {server_ib_ip}"
            )
            rc_c, out_c, err_c = ssh_run_on_node(client, client_cmd, timeout=duration + 15, quiet=True)

            # Cleanup server process
            if srv_pid:
                ssh_run_on_node(server, f"kill {srv_pid} 2>/dev/null; wait {srv_pid} 2>/dev/null", timeout=5, quiet=True)

            # Parse client output
            bw_data = _parse_bw_output(out_c)
            result[test_name] = bw_data

            if bw_data.get("bandwidth_gbps"):
                print(f"  [{server}<->{client}] {test_name}: {bw_data['bandwidth_gbps']:.2f} Gb/s")
            else:
                print(f"  [{server}<->{client}] {test_name}: FAILED")

        except Exception as e:
            print(f"  [{server}<->{client}] {test_name}: ERROR {e}")
            result[test_name] = {"status": "error", "error": str(e), "bandwidth_gbps": None}
            # Cleanup any leftover server
            ssh_run_on_node(server, f"pkill -f '{test_cmd}.*{msg_size}' 2>/dev/null", timeout=5, quiet=True)

    return result


def _parse_bw_output(text: str) -> dict[str, Any]:
    """Parse ib_write_bw / ib_read_bw output."""
    result = {"bandwidth_gbps": None, "msg_rate_mpps": None, "status": "ok"}

    if not text or "FAILED" in text or "Couldn't" in text:
        result["status"] = "failed"
        return result

    # Last numeric data line: #bytes #iterations BW_peak BW_avg MsgRate
    for line in reversed(text.strip().splitlines()):
        parts = line.strip().split()
        if len(parts) >= 5:
            try:
                int(parts[0])  # msg_size
                result["bandwidth_gbps"] = float(parts[-2])
                result["msg_rate_mpps"] = float(parts[-1])
                result["msg_size"] = int(parts[0])
                break
            except (ValueError, IndexError):
                continue

    if result["bandwidth_gbps"] is None:
        result["status"] = "failed"

    return result


def run_perftest(duration: int = DEFAULT_DURATION, msg_size: int = DEFAULT_MSG_SIZE) -> dict[str, Any]:
    """Run IB perftest across all active node pairs. Returns results dict."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    active = discover_ib_nodes()
    if len(active) < 2:
        raise RuntimeError(f"Need at least 2 IB-active nodes, found {len(active)}")

    sorted_nodes = sorted(active.keys())
    # Generate pairwise tests (adjacent pairs to minimize time)
    pairs = []
    for i in range(0, len(sorted_nodes) - 1, 2):
        pairs.append((sorted_nodes[i], sorted_nodes[i + 1]))
    # If odd number of nodes, pair last with first
    if len(sorted_nodes) % 2 == 1:
        pairs.append((sorted_nodes[-1], sorted_nodes[0]))

    print(f"[perftest] Testing {len(pairs)} pairs, duration={duration}s, msg_size={msg_size}B")

    # Run pairs sequentially (server ports would conflict if parallel)
    pair_results = []
    for server, client in pairs:
        server_ip = active[server]
        print(f"[perftest] Pair: {server} <-> {client}")
        pr = run_pair_test(server, client, server_ip, duration=duration, msg_size=msg_size)
        pair_results.append(pr)

    # Build results
    node_discovery = []
    for n in sorted_nodes:
        ip = active.get(n)
        node_discovery.append(f"node_discovery: {n} ib_ip={ip} status=active")

    results = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "method": "direct_ssh",
        "duration": str(duration),
        "msg_size": str(msg_size),
        "ib_dev": IB_DEV,
        "active_ib_nodes": len(active),
        "active_list": sorted_nodes,
        "node_discovery": node_discovery,
        "pairs": pair_results,
    }

    # Save
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUTS_DIR / f"perftest_{ts}.json"
    json_path.write_text(json.dumps(results, indent=2))
    print(f"[perftest] Results saved to {json_path}")

    import shutil
    shutil.copy2(str(json_path), str(OUTPUTS_DIR / "latest_perftest.json"))

    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IB Perftest — Direct SSH")
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION)
    parser.add_argument("--msg-size", type=int, default=DEFAULT_MSG_SIZE)
    args = parser.parse_args()

    try:
        results = run_perftest(duration=args.duration, msg_size=args.msg_size)
        print(f"\n[perftest] Done. {len(results['pairs'])} pairs tested.")
        for p in results["pairs"]:
            w = p["ib_write_bw"].get("bandwidth_gbps", "N/A")
            r = p["ib_read_bw"].get("bandwidth_gbps", "N/A")
            print(f"  {p['server']} <-> {p['client']}: write={w} Gb/s, read={r} Gb/s")
    except Exception as e:
        print(f"[perftest] Error: {e}", file=sys.stderr)
        sys.exit(1)
