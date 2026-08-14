#!/usr/bin/env python3
"""
IB Perftest Launcher — backward-compat shim.

All logic now lives in benchmarks/perftest.py.
"""
from __future__ import annotations

import argparse
import sys

from benchmarks.perftest import (  # noqa: F401
    CONTROLLER,
    DEFAULT_DURATION,
    DEFAULT_MSG_SIZE,
    DEFAULT_PORT,
    HAS_CLUSTERSHELL,
    IB_DEV,
    LOCAL_OUT_DIR,
    SERVER_STARTUP_DELAY,
    _parse_bw_output,
    discover_ib_nodes,
    get_node_ips,
    run_bw_test,
    run_pair_tests,
    run_perftest,
    submit_perftest,
)


def main():
    parser = argparse.ArgumentParser(description="IB Perftest — ClusterShell (no SLURM)")
    parser.add_argument("--nodes", type=str, default=None,
                        help="Comma-separated node list (default: auto-discover)")
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION,
                        help="Test duration per pair in seconds")
    parser.add_argument("--msg-size", type=int, default=DEFAULT_MSG_SIZE,
                        help="Message size in bytes")
    args = parser.parse_args()

    try:
        results = submit_perftest(
            nodes=args.nodes,
            duration=args.duration,
            msg_size=args.msg_size,
        )
        print(f"\n[PERFTEST] Done. {len(results['pairs'])} pairs tested.")
        for pair in results["pairs"]:
            wb = pair["ib_write_bw"]
            rb = pair["ib_read_bw"]
            w_bw = wb.get("bandwidth_gbps", "N/A")
            r_bw = rb.get("bandwidth_gbps", "N/A")
            print(f"  {pair['server']} <-> {pair['client']}: "
                  f"write={w_bw} Gb/s, read={r_bw} Gb/s")
    except Exception as e:
        print(f"[PERFTEST] Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
