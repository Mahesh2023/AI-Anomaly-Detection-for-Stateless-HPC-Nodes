#!/usr/bin/env python3
"""
Max Power Stress Test Launcher — backward-compat CLI entry point.

All logic lives in benchmarks/max_power.py.
"""
from __future__ import annotations

import argparse
import sys

from benchmarks.max_power import (  # noqa: F401
    DEFAULT_DURATION,
    DEFAULT_MONITOR_INTERVAL,
    load_latest_maxpower,
    run_max_power_standalone,
    run_max_power_test,
)


def main():
    parser = argparse.ArgumentParser(
        description="Max Power Stress Test — simultaneous CPU+Memory+IO+Net+GPU stress",
    )
    parser.add_argument("--duration", type=int, default=DEFAULT_DURATION,
                        help=f"Test duration in seconds (default: {DEFAULT_DURATION})")
    parser.add_argument("--interval", type=int, default=DEFAULT_MONITOR_INTERVAL,
                        help=f"Monitor sampling interval (default: {DEFAULT_MONITOR_INTERVAL}s)")
    parser.add_argument("--standalone", action="store_true",
                        help="Run locally without SLURM (for OIM/standalone nodes)")
    args = parser.parse_args()

    if args.standalone:
        result = run_max_power_standalone(
            duration=args.duration,
            monitor_interval=args.interval,
        )
    else:
        result = run_max_power_test(
            duration=args.duration,
            monitor_interval=args.interval,
        )

    print(f"\nCompleted. Nodes tested: {result.get('node_count', 0)}")
    summary = result.get("cluster_summary", {})
    if summary:
        print(f"Peak CPU temp: {summary.get('peak_cpu_temp_c', 'N/A')}°C")
        print(f"Peak GPU temp: {summary.get('peak_gpu_temp_c', 'N/A')}°C")
        print(f"Throttled nodes: {summary.get('throttled_nodes', [])}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
