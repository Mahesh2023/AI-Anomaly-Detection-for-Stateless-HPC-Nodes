#!/usr/bin/env python3
"""
SLURM Stress Test Launcher — backward-compat shim.

All logic now lives in benchmarks/stress.py.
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
    get_idle_node_count,
    parse_job_id,
    run_local,
    run_ssh,
    scp_from_node,
    wait_for_completion,
)
from benchmarks.stress import (  # noqa: F401
    LOCAL_OUT_DIR,
    STRESS_SCRIPT,
    parse_stress_raw_log,
    run_stress_test,
)

POLL_EVERY_SEC = 5
MAX_QUEUE_MIN = 20


def main():
    parser = argparse.ArgumentParser(description="SLURM Stress Test Launcher")
    parser.add_argument("--loop", type=int, default=0,
                        help="If > 0, repeat every N seconds")
    args = parser.parse_args()

    if args.loop > 0:
        while True:
            try:
                run_stress_test()
            except Exception as e:
                print(f"ERROR: {e}", file=sys.stderr)
            time.sleep(args.loop)
    else:
        run_stress_test()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
