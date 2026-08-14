"""
HPL (High Performance LINPACK) Benchmark Launcher.

Uploads hpl_benchmark.sh to the cluster, submits it via sbatch,
polls for completion, fetches the log, parses GFlops per node,
and writes structured JSON to outputs/hpl_<jobid>.json.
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

from settings import OUTPUTS_DIR

from ._slurm import (
    REMOTE_DIR,
    ensure_remote_dir,
    get_default_partition,
    get_idle_node_count,
    parse_job_id,
    run_ssh,
    upload_script,
    wait_for_completion,
)

# Note: parse_interleaved_log() in benchmarks._parsers provides a shared
# implementation. This module's parser is kept for backward compatibility
# but may be migrated in a future release.

LOCAL_OUT_DIR = OUTPUTS_DIR
HPL_SCRIPT = Path(__file__).resolve().parent.parent / "hpl_benchmark.sh"
POLL_EVERY_SEC = 10
MAX_QUEUE_MIN = 60


def _safe_float(s: Any, default: float = 0.0) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def parse_hpl_log(raw_text: str) -> dict[str, Any]:
    """
    Parse HPL log with <<<BEGIN_NODE / <<<END_NODE markers.

    Returns:
        {
          "node1": {
            "gflops": float,
            "n": int,
            "elapsed_sec": float,
            "mem_gb": int,
            "error": str | None
          }, ...
        }
    """
    re_begin = re.compile(r'^<<<BEGIN_NODE\s+(.+?)>>>')
    re_end   = re.compile(r'^<<<END_NODE\s+(.+?)>>>')
    re_sec   = re.compile(r'^SECTION=(.+)$')

    node_sections = {}
    active = {}

    for raw in raw_text.splitlines():
        line = raw.strip()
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
        m = re_sec.match(line)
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
        entry = {"gflops": 0.0, "n": 0, "elapsed_sec": 0.0,
                 "mem_gb": 0, "error": None}

        def _kv(sec_name, _sections=sections):
            d = {}
            for ln in _sections.get(sec_name, []):
                if "=" in ln and not ln.startswith("["):
                    k, _, v = ln.partition("=")
                    d[k.strip()] = v.strip()
            return d

        run = _kv("HPL_RUN")

        entry["n"]           = int(run.get("n", 0) or run.get("matrix_size", 0) or 0)
        entry["mem_gb"]      = int(run.get("mem_gb", 0) or int(_safe_float(run.get("mem_kb", 0)) // 1024 // 1024))
        entry["elapsed_sec"] = _safe_float(run.get("elapsed_sec"))
        entry["gflops"]      = _safe_float(run.get("gflops"))
        entry["error"]       = run.get("hpl_error") or None

        results[node] = entry

    return results


def run_hpl_benchmark(partition: str | None = None, node_count: int | None = None) -> str:
    """Upload script, submit SLURM job, wait, parse results. Returns job_id."""
    ensure_remote_dir()
    remote_script = upload_script(HPL_SCRIPT)

    if partition is None:
        partition = get_default_partition()
    if not partition:
        raise RuntimeError("No SLURM partition detected")

    if node_count is None:
        node_count = get_idle_node_count(partition)
    if node_count < 1:
        node_count = 1

    sbatch_cmd = (
        f"sbatch --partition={shlex.quote(partition)} "
        f"-N {node_count} "
        f"--ntasks-per-node=1 "
        f"--exclusive "
        f"--export=ALL,REMOTE_DIR={REMOTE_DIR} "
        f"--chdir={REMOTE_DIR} "
        f"--output={REMOTE_DIR}/slurm-%j.out "
        f"--error={REMOTE_DIR}/slurm-%j.err "
        f"{shlex.quote(remote_script)}"
    )
    rc, out, err = run_ssh(sbatch_cmd)
    if rc != 0:
        raise RuntimeError(f"sbatch failed: {err or out}")
    job_id = parse_job_id(out)
    logger.info("[HPL] Submitted job %s", job_id)

    wait_for_completion(job_id, label="HPL", poll_sec=POLL_EVERY_SEC,
                        max_queue_min=MAX_QUEUE_MIN)

    # Identify batch host
    rc, out, err = run_ssh(f"scontrol show job {job_id}")
    batch_host = None
    for line in out.splitlines():
        if "BatchHost=" in line:
            batch_host = line.split("BatchHost=")[1].split()[0]
            break

    raw_remote = f"{REMOTE_DIR}/hpl_raw_{job_id}.log"
    # Log lives on the batch host's filesystem — read via SSH jump through controller
    if batch_host:
        fetch_cmd = (
            f"ssh -o BatchMode=yes -o StrictHostKeyChecking=no {shlex.quote(batch_host)} "
            f"'cat {shlex.quote(raw_remote)} 2>/dev/null || echo \"\"'"
        )
        rc, raw_log, _ = run_ssh(fetch_cmd, timeout=30)
    else:
        rc, raw_log, _ = run_ssh(f"cat {shlex.quote(raw_remote)} 2>/dev/null || echo ''")
    logger.info("[HPL] Raw log length: %d chars (batch_host=%s)", len(raw_log), batch_host)

    parsed = parse_hpl_log(raw_log)
    logger.info("[HPL] Parsed nodes: %s", list(parsed.keys()))

    LOCAL_OUT_DIR.mkdir(exist_ok=True)
    out_file = LOCAL_OUT_DIR / f"hpl_{job_id}.json"
    result = {
        "job_id":     job_id,
        "batch_host": batch_host,
        "timestamp":  datetime.now(timezone.utc).isoformat(),
        "partition":  partition,
        "nodes":      parsed,
    }
    out_file.write_text(json.dumps(result, indent=2))
    logger.info("[HPL] Results saved to %s", out_file)

    latest = LOCAL_OUT_DIR / "latest_hpl.json"
    shutil.copy2(str(out_file), str(latest))
    logger.info("[HPL] Updated latest_hpl.json -> job %s", job_id)
    return job_id
