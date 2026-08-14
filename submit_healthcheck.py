#!/usr/bin/env python3
"""
Slurm Cluster Health Check Launcher — backward-compat shim.

All logic now lives in benchmarks/health.py.
"""
from __future__ import annotations

import argparse
import sys
import time

from benchmarks._slurm import (  # noqa: F401
    REMOTE_DIR,
    REMOTE_HOST,
    dos2unix,
    get_default_partition,
    get_idle_nodes,
    parse_job_id,
    run_local,
    run_ssh,
    scp_from_node,
    wait_for_completion,
)
from benchmarks.health import (  # noqa: F401
    JOB_SCRIPT_LOCAL,
    LOCAL_OUT_DIR,
    parse_health_raw_log,
    print_head,
    run_healthcheck,
)

POLL_EVERY_SEC = 3
MAX_NODES = None
MAX_QUEUE_MIN = 20
PRINT_HEAD_LINES = 120


def get_node_count(partition, cap=None):
    nodes = get_idle_nodes(partition)
    if not nodes:
        return 0
    return min(len(nodes), cap) if cap else len(nodes)


def main():
    parser = argparse.ArgumentParser(description="SLURM Health Check Launcher")
    parser.add_argument("--loop", type=int, default=0,
                        help="If > 0, repeat every N seconds")
    args = parser.parse_args()

    if args.loop > 0:
        print(f"[loop] Running health check every {args.loop} seconds. Ctrl+C to stop.")
        while True:
            try:
                run_healthcheck()
            except Exception as e:
                print(f"ERROR in health check cycle: {e}", file=sys.stderr)
            print(f"[loop] Sleeping {args.loop}s ...")
            time.sleep(args.loop)
    else:
        run_healthcheck()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted by user", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
