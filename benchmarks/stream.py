"""
STREAM Memory-Bandwidth Benchmark Launcher.

Uploads stream_benchmark.sh to the cluster, submits it via sbatch,
polls for completion, fetches the raw log, and writes structured
JSON to outputs/stream_<jobid>.json.
"""
from __future__ import annotations

import json
import logging
import re
import shlex
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from settings import OUTPUTS_DIR, SLURM_MAX_QUEUE_MIN, SLURM_POLL_INTERVAL

from ._slurm import (
    REMOTE_DIR,
    ensure_remote_dir,
    get_default_partition,
    get_idle_node_count,
    parse_job_id,
    run_ssh,
    scp_from_node,
    upload_script,
    wait_for_completion,
)

# Note: parse_interleaved_log() in benchmarks._parsers provides a shared
# implementation. This module's parser is kept for backward compatibility
# but may be migrated in a future release.

LOCAL_OUT_DIR = OUTPUTS_DIR
STREAM_SCRIPT = Path(__file__).resolve().parent.parent / "stream_benchmark.sh"
POLL_EVERY_SEC = SLURM_POLL_INTERVAL
MAX_QUEUE_MIN = SLURM_MAX_QUEUE_MIN


# ── Output parser ─────────────────────────────────────────────────────────

def _kv_block(lines: list[str]) -> dict[str, str]:
    """Parse key=value lines into a dict, skipping comment/header lines."""
    d = {}
    for ln in lines:
        ln = ln.strip()
        if "=" in ln and not ln.startswith("[") and not ln.startswith("---") \
                and not ln.startswith("<<<"):
            key, _, val = ln.partition("=")
            key = key.strip()
            val = val.strip()
            if key and not key.startswith("#"):
                d[key] = val
    return d


def _safe_float(d: dict[str, str], key: str, default: float | None = None) -> float | None:
    try:
        return float(d[key])
    except (KeyError, ValueError, TypeError):
        return default


def parse_stream_raw_log(raw_text: str) -> dict[str, Any]:
    """
    Parse the stream_raw_<jobid>.log into a structured dict.

    Returns:
        {
          "node1": {
            "cpu": { "threads": int, "copy_mbs": float, "scale_mbs": float,
                     "add_mbs": float, "triad_mbs": float },
            "gpus": [
              { "index": int, "name": str, "vram_mb": int,
                "copy_gbps": float, "scale_gbps": float,
                "add_gbps": float, "triad_gbps": float },
              ...
            ],
            "gpu_count": int,
            "error": str | None,
          }
        }
    """
    re_begin   = re.compile(r'^<<<BEGIN_NODE\s+(.+?)>>>')
    re_end     = re.compile(r'^<<<END_NODE\s+(.+?)>>>')
    re_section = re.compile(r'^SECTION=(.+)$')

    # Collect raw lines per (node, section)
    node_sections = {}
    active = {}   # node -> current_section

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()

        m = re_begin.match(line)
        if m:
            node = m.group(1).strip()
            active[node] = None
            node_sections.setdefault(node, {})
            continue

        m = re_end.match(line)
        if m:
            active.pop(m.group(1).strip(), None)
            continue

        m = re_section.match(line)
        if m:
            sec = m.group(1).strip()
            for node in reversed(list(active)):
                if active[node] is None:
                    active[node] = sec
                    node_sections[node].setdefault(sec, [])
                    break
            else:
                if active:
                    node = list(active)[-1]
                    active[node] = sec
                    node_sections[node].setdefault(sec, [])
            continue

        if line and active:
            for node in reversed(list(active)):
                if active[node] is not None:
                    node_sections[node].setdefault(active[node], []).append(line)
                    break

    results = {}
    for node, sections in node_sections.items():
        entry = {"cpu": {}, "gpus": [], "gpu_count": 0, "error": None}

        # ── CPU_STREAM section ───────────────────────────────────────────
        cpu_lines = sections.get("CPU_STREAM", [])
        if cpu_lines:
            kv = _kv_block(cpu_lines)
            entry["cpu"] = {
                "threads":   int(kv.get("stream_omp_threads", 0) or 0),
                "array_size": int(kv.get("stream_array_size", 0) or 0),
                "copy_mbs":  _safe_float(kv, "stream_cpu_copy_mbs",  0.0),
                "scale_mbs": _safe_float(kv, "stream_cpu_scale_mbs", 0.0),
                "add_mbs":   _safe_float(kv, "stream_cpu_add_mbs",   0.0),
                "triad_mbs": _safe_float(kv, "stream_cpu_triad_mbs", 0.0),
            }
            if kv.get("stream_cpu_error"):
                entry["error"] = kv["stream_cpu_error"]

        # ── GPU_STREAM section ───────────────────────────────────────────
        gpu_lines = sections.get("GPU_STREAM", [])
        if gpu_lines:
            kv_all = _kv_block(gpu_lines)
            gpu_count = int(kv_all.get("gpu_count", 0) or 0)
            entry["gpu_count"] = gpu_count

            if kv_all.get("gpu_stream_error"):
                entry["error"] = (entry["error"] or "") + \
                                  f" gpu:{kv_all['gpu_stream_error']}"

            for gpu_idx in range(gpu_count):
                pfx = f"gpu_{gpu_idx}_"
                gpu_entry = {
                    "index":       gpu_idx,
                    "name":        kv_all.get(f"{pfx}name", ""),
                    "vram_mb":     int(_safe_float(kv_all, f"{pfx}vram_mb", 0) or 0),
                    "sm_count":    int(_safe_float(kv_all, f"{pfx}sm_count", 0) or 0),
                    "copy_gbps":   _safe_float(kv_all, f"{pfx}stream_copy_gbps",  0.0),
                    "scale_gbps":  _safe_float(kv_all, f"{pfx}stream_scale_gbps", 0.0),
                    "add_gbps":    _safe_float(kv_all, f"{pfx}stream_add_gbps",   0.0),
                    "triad_gbps":  _safe_float(kv_all, f"{pfx}stream_triad_gbps", 0.0),
                }
                if any(gpu_entry[k] for k in
                       ("name", "copy_gbps", "triad_gbps")):
                    entry["gpus"].append(gpu_entry)

        results[node] = entry
    return results


# ── Main runner ───────────────────────────────────────────────────────────

def run_stream_benchmark(partition: str | None = None, node_count: int | None = None,
                         gpu_per_node: int | None = None, no_gpu: bool = False) -> str:
    """Submit and collect STREAM benchmark results. Returns job_id."""

    ensure_remote_dir()
    remote_script = upload_script(STREAM_SCRIPT)

    # Resolve partition and node count
    if partition is None:
        partition = get_default_partition()
    if not partition:
        raise RuntimeError("No SLURM partition detected")

    if node_count is None:
        node_count = get_idle_node_count(partition)
    if node_count < 1:
        raise RuntimeError(
            f"No idle nodes in partition '{partition}'"
        )
    logger.info("Partition=%s, nodes=%d", partition, node_count)

    # Build sbatch flags
    gres_flag = ""
    if not no_gpu and gpu_per_node and gpu_per_node > 0:
        gres_flag = f"--gres=gpu:{gpu_per_node}"
        logger.info("Requesting %d GPU(s) per node", gpu_per_node)

    submit_cmd = (
        f"sbatch -p {shlex.quote(partition)} "
        f"-N {node_count} "
        f"--ntasks-per-node=1 "
        f"--exclusive "
        f"{gres_flag} "
        f"--export=ALL,REMOTE_DIR={REMOTE_DIR} "
        f"--chdir={REMOTE_DIR} "
        f"--output={REMOTE_DIR}/slurm-%j.out "
        f"--error={REMOTE_DIR}/slurm-%j.err "
        f"{remote_script}"
    )
    rc, out, err = run_ssh(submit_cmd)
    if rc != 0:
        raise RuntimeError(f"sbatch failed:\n{err}\n{out}")

    job_id = parse_job_id(out)
    logger.info("[STREAM %s] Submitted", job_id)
    wait_for_completion(job_id, label="STREAM")

    # Identify batch host
    rc, out, err = run_ssh(f"scontrol show job {job_id}")
    batch_host = None
    for line in out.splitlines():
        if "BatchHost=" in line:
            batch_host = line.split("BatchHost=")[1].split()[0]
            break
    if not batch_host:
        raise RuntimeError("Could not detect BatchHost")

    LOCAL_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Fetch raw log
    raw_remote = f"{REMOTE_DIR}/stream_raw_{job_id}.log"
    raw_local  = LOCAL_OUT_DIR / f"stream_raw_{job_id}.log"
    scp_from_node(batch_host, raw_remote, str(raw_local))
    logger.info("Fetched raw log -> %s", raw_local)

    # Fetch stdout / stderr / summary
    for suffix in [f"slurm-{job_id}.out", f"slurm-{job_id}.err",
                   f"stream_{job_id}.txt"]:
        try:
            scp_from_node(batch_host,
                          f"{REMOTE_DIR}/{suffix}",
                          str(LOCAL_OUT_DIR / suffix))
        except Exception:
            pass

    # Parse and write JSON
    raw_text    = raw_local.read_text(errors="replace")
    parsed      = parse_stream_raw_log(raw_text)

    stream_json = {
        "type":        "stream_benchmark",
        "job_id":      job_id,
        "batch_host":  batch_host,
        "timestamp":   datetime.now(timezone.utc).isoformat(),
        "partition":   partition,
        "node_count":  len(parsed),
        "gpu_per_node": gpu_per_node or 0,
        "nodes":       parsed,
    }

    json_path = LOCAL_OUT_DIR / f"stream_{job_id}.json"
    json_path.write_text(json.dumps(stream_json, indent=2))
    logger.info("Wrote stream JSON -> %s", json_path)

    latest = LOCAL_OUT_DIR / "latest_stream.json"
    shutil.copy2(str(json_path), str(latest))
    logger.info("Updated latest_stream.json -> job %s", job_id)

    _print_summary(stream_json)
    return job_id


def _print_summary(data: dict[str, Any]) -> None:
    """Log a quick bandwidth summary."""
    sep = "=" * 60
    logger.info(sep)
    logger.info("  STREAM Benchmark — Job %s", data["job_id"])
    logger.info(sep)
    for node, nd in data["nodes"].items():
        logger.info("")
        logger.info("  Node: %s", node)
        cpu = nd.get("cpu", {})
        if cpu.get("triad_mbs"):
            logger.info("    CPU  (threads=%s)", cpu.get("threads", "?"))
            logger.debug("      Copy  : %10.1f MB/s", cpu.get("copy_mbs", 0))
            logger.debug("      Scale : %10.1f MB/s", cpu.get("scale_mbs", 0))
            logger.debug("      Add   : %10.1f MB/s", cpu.get("add_mbs", 0))
            logger.info("      Triad : %10.1f MB/s  <- headline", cpu.get("triad_mbs", 0))
        else:
            logger.info("    CPU  : no data  (error=%s)", nd.get("error"))

        gpus = nd.get("gpus", [])
        if gpus:
            for g in gpus:
                logger.info(
                    "    GPU %s : %s  (%s MiB)",
                    g["index"], g.get("name", "?"), g.get("vram_mb", 0),
                )
                logger.debug("      Copy  : %8.2f GB/s", g.get("copy_gbps", 0))
                logger.debug("      Scale : %8.2f GB/s", g.get("scale_gbps", 0))
                logger.debug("      Add   : %8.2f GB/s", g.get("add_gbps", 0))
                logger.info("      Triad : %8.2f GB/s  <- headline", g.get("triad_gbps", 0))
        elif nd.get("gpu_count", 0) == 0:
            logger.info("    GPU  : none detected")
        else:
            logger.info(
                "    GPU  : detected %d GPU(s) but no bandwidth data (error=%s)",
                nd["gpu_count"], nd.get("error"),
            )
    logger.info(sep)
