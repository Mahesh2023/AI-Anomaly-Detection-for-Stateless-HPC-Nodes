#!/usr/bin/env python3
"""
Combined launcher: submits SLURM jobs, runs predictions, then starts the dashboard.

Usage:
    python run_all.py                       # healthcheck + dashboard
    python run_all.py --stress              # healthcheck + stress test + dashboard
    python run_all.py --predict             # healthcheck + AI predictions + dashboard
    python run_all.py --stress --predict    # all three + dashboard
    python run_all.py --skip-healthcheck    # just start dashboard (uses existing data)
    python run_all.py --loop 300            # healthcheck every 5 min in background + dashboard
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path


def run_healthcheck_once() -> bool:
    """Run a single SLURM health check."""
    from benchmarks.health import run_healthcheck
    try:
        job_id = run_healthcheck()
        print(f"[run_all] Health check complete, job_id={job_id}")
        return True
    except Exception as e:
        print(f"[run_all] Health check failed: {e}")
        return False


def run_healthcheck_loop(interval_sec: int) -> None:
    """Run health checks in a loop (meant for background thread)."""
    from benchmarks.health import run_healthcheck
    while True:
        try:
            job_id = run_healthcheck()
            print(f"[bg-healthcheck] Complete, job_id={job_id}")
        except Exception as e:
            print(f"[bg-healthcheck] Error: {e}")
        print(f"[bg-healthcheck] Sleeping {interval_sec}s ...")
        time.sleep(interval_sec)


def run_continuous_loop(interval_sec: int, do_stress: bool = True, do_predict: bool = True) -> None:
    """Run stress test + AI predictions continuously in a background thread."""
    cycle = 0
    while True:
        cycle += 1
        print(f"\n{'='*50}")
        print(f"  [continuous] Cycle {cycle} starting")
        print(f"{'='*50}")
        if do_stress:
            print(f"[continuous] Running stress test (cycle {cycle})...")
            run_stress_test_once()
        if do_predict:
            print(f"[continuous] Running AI predictions (cycle {cycle})...")
            run_predictions_once()
        print(f"[continuous] Cycle {cycle} complete. Sleeping {interval_sec}s...")
        time.sleep(interval_sec)


def run_anomaly_cycle(on_sec: int = 120, off_sec: int = 180) -> None:
    """Auto-toggle anomaly simulation: ON for on_sec, OFF for off_sec, repeat.

    Writes a flag file that the dashboard reads to toggle anomaly mode.
    Default: ON for 2 min, OFF for 3 min (5 min cycle).
    """
    flag_path = Path("outputs/.anomaly_active")
    cycle = 0
    while True:
        cycle += 1
        # Turn ON
        flag_path.write_text("1")
        print(f"[anomaly-cycle] Cycle {cycle}: ANOMALIES ON for {on_sec}s")
        time.sleep(on_sec)
        # Turn OFF
        flag_path.unlink(missing_ok=True)
        print(f"[anomaly-cycle] Cycle {cycle}: ANOMALIES OFF for {off_sec}s")
        time.sleep(off_sec)


def run_stress_test_once() -> bool:
    """Run a single stress test."""
    from benchmarks.stress import run_stress_test
    try:
        job_id = run_stress_test()
        print(f"[run_all] Stress test complete, job_id={job_id}")
        return True
    except Exception as e:
        print(f"[run_all] Stress test failed: {e}")
        return False


def run_predictions_once() -> bool:
    """Run AI predictions on current data."""
    from data import get_full_cluster_status
    from predictor import load_latest_stress, run_all_predictions
    try:
        cluster = get_full_cluster_status()
        stress = load_latest_stress()
        preds = run_all_predictions(cluster, stress)
        print("[run_all] Predictions complete")
        return True
    except Exception as e:
        print(f"[run_all] Predictions failed: {e}")
        return False


def start_dashboard(port: int, host: str, debug: bool) -> None:
    """Start the Dash dashboard."""
    from dashboard import app
    print(f"[run_all] Starting dashboard on {host}:{port}")
    app.run(host=host, port=port, debug=debug, use_reloader=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="HPC Health Check + Dashboard Launcher")
    parser.add_argument("--skip-healthcheck", action="store_true",
                        help="Skip initial health check, just start dashboard")
    parser.add_argument("--stress", action="store_true",
                        help="Also run stress test on SLURM nodes")
    parser.add_argument("--predict", action="store_true",
                        help="Run AI predictions after data collection")
    parser.add_argument("--loop", type=int, default=0,
                        help="If > 0, run health checks every N seconds in background")
    parser.add_argument("--continuous", type=int, default=0,
                        help="If > 0, run stress test + AI predictions every N seconds")
    parser.add_argument("--anomaly-cycle", action="store_true",
                        help="Auto-toggle anomaly simulation (2min ON / 3min OFF)")
    parser.add_argument("--port", type=int, default=8050,
                        help="Dashboard port (default: 8050)")
    parser.add_argument("--host", default="0.0.0.0",
                        help="Dashboard host (default: 0.0.0.0)")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    print("=" * 60)
    print("  HPC Health Check + Dashboard Launcher")
    print("=" * 60)

    # Step 1: Run initial health check (unless skipped)
    if not args.skip_healthcheck:
        print("[run_all] Running initial health check...")
        run_healthcheck_once()
    else:
        print("[run_all] Skipping initial health check (using existing data)")

    # Step 2: Run stress test if requested
    if args.stress:
        print("[run_all] Running stress test...")
        run_stress_test_once()

    # Step 3: Run AI predictions if requested
    if args.predict:
        print("[run_all] Running AI predictions...")
        run_predictions_once()

    # Step 4: Start background health check loop if requested
    if args.loop > 0:
        print(f"[run_all] Starting background health check every {args.loop}s")
        t = threading.Thread(target=run_healthcheck_loop, args=(args.loop,), daemon=True)
        t.start()

    # Step 5: Start continuous stress + predict loop if requested
    if args.continuous > 0:
        print(f"[run_all] Starting continuous stress+predict every {args.continuous}s")
        t = threading.Thread(target=run_continuous_loop,
                             args=(args.continuous, args.stress, args.predict or True),
                             daemon=True)
        t.start()

    # Step 6: Start anomaly auto-cycle if requested
    if args.anomaly_cycle:
        print("[run_all] Starting anomaly auto-cycle (2min ON / 3min OFF)")
        t = threading.Thread(target=run_anomaly_cycle, daemon=True)
        t.start()

    # Step 7: Start dashboard (blocking)
    start_dashboard(args.port, args.host, args.debug)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nShutdown requested")
        sys.exit(0)
