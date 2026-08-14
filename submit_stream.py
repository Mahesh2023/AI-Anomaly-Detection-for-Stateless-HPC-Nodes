#!/usr/bin/env python3
"""
STREAM Memory-Bandwidth Benchmark Launcher — backward-compat shim.

All logic now lives in benchmarks/stream.py.  Import from there directly,
or continue to use this module as before.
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
    parse_job_id,
    run_local,
    run_ssh,
    scp_from_node,
    wait_for_completion,
)
from benchmarks._slurm import (
    get_idle_node_count as get_idle_node_count,
)
from benchmarks.stream import (  # noqa: F401
    LOCAL_OUT_DIR,
    STREAM_SCRIPT,
    _kv_block,
    _print_summary,
    _safe_float,
    parse_stream_raw_log,
    run_stream_benchmark,
)

# Legacy aliases
run_ssh = run_ssh
POLL_EVERY_SEC = 5
MAX_QUEUE_MIN = 20


def main():
    parser = argparse.ArgumentParser(
        description="STREAM Memory-Bandwidth Benchmark Launcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--partition", "-p", default=None)
    parser.add_argument("--nodes", "-N", type=int, default=None)
    parser.add_argument("--gpu", type=int, default=None, metavar="N")
    parser.add_argument("--no-gpu", action="store_true")
    parser.add_argument("--loop", type=int, default=0, metavar="SECS")
    args = parser.parse_args()

    kwargs = dict(
        partition=args.partition,
        node_count=args.nodes,
        gpu_per_node=args.gpu,
        no_gpu=args.no_gpu,
    )
    if args.loop > 0:
        while True:
            try:
                run_stream_benchmark(**kwargs)
            except Exception as e:
                print(f"ERROR: {e}", file=sys.stderr)
            time.sleep(args.loop)
    else:
        run_stream_benchmark(**kwargs)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
