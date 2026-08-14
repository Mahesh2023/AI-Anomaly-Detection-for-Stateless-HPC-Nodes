"""
benchmarks/max_power.py — Max Power Stress Test orchestrator.

Submits max_power_stress.sh to the cluster via SLURM (or runs standalone),
collects per-node results and monitor CSVs, and produces a unified JSON report.
"""
from __future__ import annotations

import csv
import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

from settings import OUTPUTS_DIR

from ._slurm import (
    REMOTE_DIR,
    ensure_remote_dir,
    get_batch_host,
    get_default_partition,
    get_idle_node_count,
    get_idle_nodes,
    parse_job_id,
    run_ssh,
    scp_from_node,
    upload_script,
    wait_for_completion,
)

LOCAL_OUT_DIR = OUTPUTS_DIR
MAX_POWER_SCRIPT = Path(__file__).resolve().parent.parent / "max_power_stress.sh"

# Default test parameters
DEFAULT_DURATION = 300      # 5 minutes
DEFAULT_MONITOR_INTERVAL = 5


# ── Monitor CSV parser ────────────────────────────────────────────────────

def parse_monitor_csv(csv_path):
    """Parse a monitor CSV into a list of dicts with typed values."""
    rows = []
    try:
        with open(csv_path, errors="replace") as f:
            reader = csv.DictReader(f)
            for row in reader:
                typed = {}
                for k, v in row.items():
                    k = k.strip()
                    try:
                        typed[k] = float(v)
                    except (ValueError, TypeError):
                        typed[k] = v
                rows.append(typed)
    except (OSError, csv.Error):
        logger.debug("Failed to parse monitor CSV %s", csv_path, exc_info=True)
    return rows


def compute_monitor_stats(monitor_data):
    """Compute peak/avg/min statistics from monitor snapshots."""
    if not monitor_data:
        return {}

    stats = {}
    numeric_keys = [
        "cpu_freq_mhz", "cpu_temp_c", "gpu_temp_c", "gpu_power_w",
        "gpu_util_pct", "mem_used_gb", "load_1m", "load_5m", "io_util_pct",
    ]
    for key in numeric_keys:
        vals = [r.get(key, 0) for r in monitor_data if isinstance(r.get(key), (int, float))]
        if vals:
            stats[key] = {
                "min": round(min(vals), 2),
                "max": round(max(vals), 2),
                "avg": round(sum(vals) / len(vals), 2),
                "samples": len(vals),
            }
    return stats


# ── Result JSON parser ────────────────────────────────────────────────────

def parse_node_result(json_path):
    """Parse a per-node maxpower result JSON."""
    try:
        return json.loads(Path(json_path).read_text(errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        logger.debug("Failed to parse node result %s", json_path, exc_info=True)
        return None


# ── SLURM submission ──────────────────────────────────────────────────────

def run_max_power_test(duration=DEFAULT_DURATION, monitor_interval=DEFAULT_MONITOR_INTERVAL):
    """Submit the max power stress test via SLURM.

    Returns a dict with job_id, per-node results, and monitor stats.
    """
    ensure_remote_dir()
    remote_script = upload_script(MAX_POWER_SCRIPT)

    partition = get_default_partition()
    if not partition:
        raise RuntimeError("No SLURM partition detected")
    node_count = get_idle_node_count(partition)
    if node_count < 1:
        raise RuntimeError(f"No idle nodes in partition '{partition}'")

    idle_nodes = get_idle_nodes(partition)
    logger.info("Partition=%s, nodes=%d, duration=%ds, interval=%ds",
                partition, node_count, duration, monitor_interval)

    submit_cmd = (
        f"sbatch -p {partition} -N {node_count} --ntasks-per-node=1 --exclusive "
        f"--time=00:{max(duration // 60 + 5, 10)}:00 "
        f"--export=ALL,REMOTE_DIR={REMOTE_DIR},"
        f"DURATION={duration},MONITOR_INTERVAL={monitor_interval} "
        f"--chdir={REMOTE_DIR} "
        f"--output={REMOTE_DIR}/slurm-%j.out "
        f"--error={REMOTE_DIR}/slurm-%j.err "
        f"{remote_script}"
    )
    rc, out, err = run_ssh(submit_cmd)
    if rc != 0:
        raise RuntimeError(f"sbatch failed:\n{err}\n{out}")

    job_id = parse_job_id(out)
    logger.info("[MAX_POWER %s] Submitted to %d nodes", job_id, node_count)
    wait_for_completion(job_id, label="MAX_POWER", max_queue_min=30)

    # Fetch results from batch host
    batch_host = get_batch_host(job_id)
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)

    return _collect_results(job_id, batch_host, idle_nodes)


def run_max_power_standalone(duration=DEFAULT_DURATION, monitor_interval=DEFAULT_MONITOR_INTERVAL):
    """Run the max power stress test locally (no SLURM).

    For use on standalone nodes like the OIM.
    Returns a dict with results.
    """
    import os
    import subprocess

    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["DURATION"] = str(duration)
    env["MONITOR_INTERVAL"] = str(monitor_interval)
    env["REMOTE_DIR"] = str(LOCAL_OUT_DIR)

    logger.info("Standalone mode: duration=%ds, interval=%ds", duration, monitor_interval)

    proc = subprocess.run(
        ["bash", str(MAX_POWER_SCRIPT)],
        env=env, capture_output=True, text=True,
        timeout=duration + 120,
    )

    if proc.returncode != 0:
        logger.error("Script stderr:\n%s", proc.stderr[:2000])

    # Save raw output
    raw_log = LOCAL_OUT_DIR / f"maxpower_raw_standalone_{os.getpid()}.log"
    raw_log.write_text(proc.stdout + "\n" + proc.stderr, errors="replace")

    # Find result files
    import socket
    hostname = socket.gethostname().split(".")[0]
    result_files = list(LOCAL_OUT_DIR.glob(f"maxpower_standalone_*_{hostname}.json"))
    monitor_files = list(LOCAL_OUT_DIR.glob(f"maxpower_monitor_standalone_*_{hostname}.csv"))

    nodes = {}
    monitor_stats = {}

    for rf in result_files:
        data = parse_node_result(rf)
        if data:
            nodes[data.get("host", hostname)] = data

    for mf in monitor_files:
        mdata = parse_monitor_csv(str(mf))
        stats = compute_monitor_stats(mdata)
        node = mf.stem.split("_")[-1]
        monitor_stats[node] = {"stats": stats, "samples": len(mdata)}

    report = {
        "type": "max_power_stress",
        "mode": "standalone",
        "job_id": f"standalone_{os.getpid()}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration_sec": duration,
        "node_count": len(nodes),
        "nodes": nodes,
        "monitor_stats": monitor_stats,
        "raw_log": str(raw_log),
    }

    # Save JSON
    json_path = LOCAL_OUT_DIR / f"maxpower_standalone_{os.getpid()}.json"
    json_path.write_text(json.dumps(report, indent=2))
    latest = LOCAL_OUT_DIR / "latest_maxpower.json"
    shutil.copy2(str(json_path), str(latest))
    logger.info("Wrote %s", json_path)

    return report


def _collect_results(job_id, batch_host, node_list):
    """Fetch and parse results from all nodes after a SLURM job."""
    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    nodes = {}
    monitor_stats = {}

    # Fetch raw log
    raw_remote = f"{REMOTE_DIR}/maxpower_raw_{job_id}.log"
    raw_local = str(LOCAL_OUT_DIR / f"maxpower_raw_{job_id}.log")
    try:
        scp_from_node(batch_host, raw_remote, raw_local)
    except Exception as e:
        logger.warning("Could not fetch raw log: %s", e)

    # Fetch per-node result JSONs and monitor CSVs
    for node in node_list:
        # Result JSON
        result_remote = f"{REMOTE_DIR}/maxpower_{job_id}_{node}.json"
        result_local = str(LOCAL_OUT_DIR / f"maxpower_{job_id}_{node}.json")
        try:
            scp_from_node(node, result_remote, result_local)
            data = parse_node_result(result_local)
            if data:
                nodes[node] = data
        except Exception as e:
            logger.warning("Could not fetch result for %s: %s", node, e)

        # Monitor CSV
        monitor_remote = f"{REMOTE_DIR}/maxpower_monitor_{job_id}_{node}.csv"
        monitor_local = str(LOCAL_OUT_DIR / f"maxpower_monitor_{job_id}_{node}.csv")
        try:
            scp_from_node(node, monitor_remote, monitor_local)
            mdata = parse_monitor_csv(monitor_local)
            stats = compute_monitor_stats(mdata)
            monitor_stats[node] = {"stats": stats, "samples": len(mdata)}
        except Exception as e:
            logger.warning("Could not fetch monitor for %s: %s", node, e)

    # Fetch stdout/stderr
    for suffix in [f"slurm-{job_id}.out", f"slurm-{job_id}.err"]:
        try:
            scp_from_node(batch_host, f"{REMOTE_DIR}/{suffix}",
                          str(LOCAL_OUT_DIR / suffix))
        except (OSError, RuntimeError):
            logger.debug("Could not fetch SLURM log %s", suffix, exc_info=True)

    # Build combined report
    report = {
        "type": "max_power_stress",
        "mode": "slurm",
        "job_id": job_id,
        "batch_host": batch_host,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "node_count": len(nodes),
        "nodes": nodes,
        "monitor_stats": monitor_stats,
    }

    # Aggregate cluster-wide stats
    if nodes:
        all_peak_temps = [n.get("peak_cpu_temp_c", 0) for n in nodes.values()]
        all_peak_gpu = [n.get("peak_gpu_temp_c", 0) for n in nodes.values()]
        all_peak_power = [n.get("peak_gpu_power_w", 0) for n in nodes.values()]
        throttled = [n.get("host", "?") for n in nodes.values()
                     if n.get("throttle_detected")]
        report["cluster_summary"] = {
            "peak_cpu_temp_c": max(all_peak_temps) if all_peak_temps else 0,
            "peak_gpu_temp_c": max(all_peak_gpu) if all_peak_gpu else 0,
            "peak_gpu_power_w": max(all_peak_power) if all_peak_power else 0,
            "throttled_nodes": throttled,
            "all_passed": len(throttled) == 0,
        }

    json_path = LOCAL_OUT_DIR / f"maxpower_{job_id}.json"
    json_path.write_text(json.dumps(report, indent=2))
    latest = LOCAL_OUT_DIR / "latest_maxpower.json"
    shutil.copy2(str(json_path), str(latest))
    logger.info("Wrote %s", json_path)

    return report


# ── Result loader ─────────────────────────────────────────────────────────

def load_latest_maxpower():
    """Load the latest max power stress test results."""
    latest = LOCAL_OUT_DIR / "latest_maxpower.json"
    if latest.exists():
        try:
            return json.loads(latest.read_text(errors="replace"))
        except (OSError, json.JSONDecodeError, ValueError):
            logger.debug("Failed to read %s", latest, exc_info=True)
    # Fallback: find most recent
    files = sorted(LOCAL_OUT_DIR.glob("maxpower_*.json"), reverse=True)
    for f in files:
        if f.name.startswith("maxpower_raw") or f.name.startswith("maxpower_monitor"):
            continue
        try:
            return json.loads(f.read_text(errors="replace"))
        except (OSError, json.JSONDecodeError, ValueError):
            logger.debug("Failed to read fallback file %s", f, exc_info=True)
            continue
    return None


def get_maxpower_history():
    """Return list of available max power test results for dropdown."""
    files = sorted(LOCAL_OUT_DIR.glob("maxpower_*.json"), reverse=True)
    results = []
    for f in files:
        if "raw" in f.name or "monitor" in f.name or f.name == "latest_maxpower.json":
            continue
        try:
            data = json.loads(f.read_text(errors="replace"))
            job_id = data.get("job_id", "?")
            ts = data.get("timestamp", "")[:19]
            n_nodes = data.get("node_count", 0)
            mode = data.get("mode", "?")
            dur = data.get("duration_sec", "?")
            results.append({
                "label": f"Job {job_id} — {ts} ({n_nodes} nodes, {dur}s, {mode})",
                "value": str(f),
            })
        except (OSError, json.JSONDecodeError, ValueError):
            logger.debug("Failed to read history file %s", f, exc_info=True)
            continue
    return results
